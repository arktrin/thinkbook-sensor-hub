"""Preview ThinkBook USB cameras and control the IR illuminator via MS-XU."""
import ctypes as ct
import fcntl
import os
import signal
import struct
import subprocess as sp
from pathlib import Path


UNITS = {'rgb': 'thinkbook-rgb-preview.service', 'ir': 'thinkbook-ir-lit.service'}


def active(unit):
    return sp.run(['systemctl', '--user', 'is-active', '--quiet', unit]).returncode == 0


def status():
    for mode, unit in UNITS.items():
        try:
            device = find_camera(mode == 'ir')
        except RuntimeError as err:
            print(f'{mode}  {err}')
            continue
        try:
            state = 'open' if active(unit) else 'closed'
        except FileNotFoundError:
            state = 'unknown (systemctl unavailable)'
        print(f'{mode}  {device}  preview {state}')


class Query(ct.Structure):
    _fields_ = [('unit', ct.c_uint8), ('selector', ct.c_uint8),
                ('query', ct.c_uint8), ('size', ct.c_uint16), ('data', ct.c_void_p)]


def find_camera(ir):
    name = 'Integrated IR Camera' if ir else 'Integrated Camera'
    for video in Path('/sys/class/video4linux').glob('video*'):
        interface = (video / 'device').resolve()
        usb = interface.parent
        try:
            if ((video / 'index').read_text().strip() == '0'
                    and (interface / 'interface').read_text().strip() == name
                    and (interface / 'bInterfaceNumber').read_text().strip() == ('02' if ir else '00')
                    and (usb / 'idProduct').read_text().strip() == '2183'
                    and (usb / 'idVendor').read_text().strip() == '5986'):
                if ir and (usb / 'bcdDevice').read_text().strip() != '3607':
                    raise RuntimeError('Unexpected camera module revision. Check the IR illumination mode.')
                return '/dev/' + video.name
        except FileNotFoundError:
            continue
    raise RuntimeError(f'Could not find {name} (5986:2183)')


# UVC 1.5 Microsoft extension, unit 7, selector 6. Only the tested IR
# interface (3) and its advertised alternating illumination mode are used.
OFF = bytes.fromhex('01 03 01 00 00 00 00 00 00')
ALTERNATE = bytes.fromhex('01 03 02 00 00 00 00 00 00')
SUPPORTED = bytes.fromhex('01 03 03 00 00 00 00 00 00')


def xu(fd, op, size=9, data=None):
    buf = ct.create_string_buffer(size)
    if data is not None:
        buf.raw = data
    ctl = Query(7, 6, op, size, ct.addressof(buf))
    fcntl.ioctl(fd, 0xc0107521, ctl)
    return bytes(buf)


def shutter_closed(fd):
    buf = bytearray(struct.pack('Ii', 0x009a0910, 0))
    fcntl.ioctl(fd, 0xc008561b, buf)
    return struct.unpack('Ii', buf)[1] != 0


def brighter(a, b):
    return a if sum(a[::31]) > sum(b[::31]) else b


def stop_child(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=1)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()


PLAYER = ['/usr/bin/mpv', '--no-config', '--profile=low-latency', '--no-audio',
          '--no-cache', '--untimed', '--no-resume-playback', '--no-save-position-on-quit',
          '--really-quiet']


def preview_ir(fd, device):
    if (xu(fd, 0x85, 2) != b'\x09\x00' or xu(fd, 0x83) != SUPPORTED
            or xu(fd, 0x81) != OFF):
        raise RuntimeError('Unexpected IR camera mode. Close other apps that use the camera.')
    if shutter_closed(fd):
        raise RuntimeError('The camera reports that the privacy shutter is closed. Open it and try again.')
    cam = out = None
    size = 640 * 360
    try:
        xu(fd, 1, data=ALTERNATE)
        if xu(fd, 0x81) != ALTERNATE:
            raise RuntimeError('The camera did not confirm the IR illumination mode.')
        cam = sp.Popen(['/usr/bin/ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'error',
                        '-f', 'v4l2', '-input_format', 'gray', '-video_size', '640x360',
                        '-framerate', '30', '-i', device, '-an', '-c:v', 'copy',
                        '-f', 'rawvideo', 'pipe:1'], stdout=sp.PIPE)
        while out is None or out.poll() is None:
            a = cam.stdout.read(size)
            b = cam.stdout.read(size)
            if len(a) != size or len(b) != size:
                raise RuntimeError('The video stream stopped. Check whether another app is using the camera.')
            if out is None:
                if shutter_closed(fd):
                    raise RuntimeError('Open the privacy shutter before starting the preview.')
                if xu(fd, 0x81) != ALTERNATE:
                    xu(fd, 1, data=ALTERNATE)
                if xu(fd, 0x81) != ALTERNATE:
                    raise RuntimeError('Could not turn on the IR illuminator.')
                out = sp.Popen(PLAYER + ['--title=IR camera with illumination · Press Q to close',
                                         '--demuxer=rawvideo', '--demuxer-rawvideo-w=640',
                                         '--demuxer-rawvideo-h=360', '--demuxer-rawvideo-mp-format=gray',
                                         '--demuxer-rawvideo-fps=15', '-'], stdin=sp.PIPE)
            try:
                out.stdin.write(brighter(a, b))
                out.stdin.flush()
            except BrokenPipeError:
                break
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            stop_child(cam)
            stop_child(out)
        finally:
            if xu(fd, 0x81) != OFF:
                xu(fd, 1, data=OFF)
            if xu(fd, 0x81) != OFF:
                raise RuntimeError('Could not confirm that the IR illuminator is off.')


def handle_stop(*_):
    raise SystemExit(0)


def show(ir):
    device = find_camera(ir)
    if not ir:
        return os.execv(PLAYER[0], PLAYER + ['--title=Color camera · Press Q to close',
                 '--demuxer-lavf-format=video4linux2',
                 '--demuxer-lavf-o=video_size=1920x1080,input_format=mjpeg,framerate=30',
                 'av://v4l2:' + device])
    signal.signal(signal.SIGTERM, handle_stop)
    signal.signal(signal.SIGINT, handle_stop)
    fd = os.open(device, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        preview_ir(fd, device)
    finally:
        os.close(fd)


if __name__ == '__main__':
    import sys
    if sys.argv[1:] not in (['rgb'], ['ir']):
        sys.exit('Run "thinkbook-camera rgb" or "thinkbook-camera ir".')
    try:
        show(sys.argv[1] == 'ir')
    except (OSError, RuntimeError) as err:
        sys.exit(str(err))
