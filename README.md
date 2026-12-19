# ThinkBook Sensor Hub — Lenovo ThinkBook 16 G8+ IPH (21VH)

Linux tools for testing the sensors, cameras and keyboard backlight on this
ThinkBook. Each tool runs independently.

![Front view of the top bezel. The optional ToF sensor is on the far left, with the ambient light sensor next to it. The camera is in the center.](top-bezel.png)

Facing the screen, look to the left of the first microphone for the
**ToF sensor (1)** and **ambient light sensor (2)**. The ToF sensor is optional.
See the [full camera guide](guide.svg) for the shutter controls, infrared
preview and troubleshooting.

| Device | Command | Interface |
| --- | --- | --- |
| Time-of-flight (ToF) sensor | `./thinkbook-tof --live` | Intel Sensor Hub (ISH), custom HID reports |
| Ambient light sensor | `./thinkbook-light --live` | Intel ISH, Linux IIO |
| Color and infrared cameras | `./thinkbook-camera rgb` or `./thinkbook-camera ir` | USB, V4L2 |
| Keyboard backlight | `./thinkbook-kbd` | Linux LED controls, with two read-only ISH indicators |

The ToF sensor is most likely an **ams OSRAM TMF8821**. The userspace
driver in [tof.py](tof.py) decodes two custom HID reports from the hub.
Once the hub firmware and permissions are in place, you can read both
sensors without opening the camera, running Windows or using `sudo`.

Firmware is not bundled. If the hub fails to start, you can
[get the ISH firmware from your Windows driver](#get-the-ish-firmware-from-your-windows-driver).

## Quick start

Run these commands from the project directory. Use `--help` with any tool
to see its options. If the tools are on your `PATH`, you can omit `./`.

```sh
./thinkbook-status
./thinkbook-tof --once
./thinkbook-light
./thinkbook-tof --live
```

If the ToF channels are missing or access is denied, see
[Sensor Hub setup](#sensor-hub-setup). A channel marked `disabled` is
available but idle. The ToF tool enables it while reading.

### Requirements

- **Linux 7.0 or later is recommended for the sensors on this ThinkBook.**
  Run `uname -r` to check your kernel. See [Kernel compatibility](#kernel-compatibility)
  if you use an older kernel.
- Python 3 for the command-line tools. The firmware helper and offline
  tests require Python 3.12 or later.
- Linux with Intel ISH, `hid_sensor_custom` for ToF and `hid_sensor_als`
  with the Industrial I/O (IIO) subsystem for ambient light.
- PySide6 for the three graphical tools. The keyboard test also uses
  `brightnessctl` and needs access to `platform::kbd_backlight`.
- V4L2 and mpv for camera previews. The IR preview also uses FFmpeg.

### Using another Linux distribution

These tools were tested on the 21VH configuration described below. Check these
details before using it on a different Linux installation.

| Component | What to check |
| --- | --- |
| ToF and ambient light | The kernel must expose the expected HID and IIO devices. You can run `./thinkbook-tof --once` and `./thinkbook-light` without systemd. |
| Camera controls and status | `status` and `stop` call `systemctl --user`. Previews also use `systemd-run --user` and require a running systemd user session. |
| Executable paths | The scripts expect Python 3, mpv, FFmpeg and brightnessctl in `/usr/bin` for the features that use them. Check with `command -v python3 mpv ffmpeg brightnessctl`. |
| Device permissions | The setup below uses udev. Choose a private group on your machine for ToF access. Camera and keyboard LED permissions are separate. |
| Firmware | Check whether your system already supplies a working image. The optional helper writes to `/usr/lib/firmware/updates/intel/ish/`. Verify that your kernel searches this location before installing. |

The firmware helper checks the specific 21VH DMI and PCI IDs. Camera
discovery also checks the USB ID `5986:2183` and, for infrared, the module
revision `3607`. These hardware checks apply on every distribution.

### Commands

| Command | Result |
| --- | --- |
| `./thinkbook-status` | List devices and check camera previews without starting them |
| `./thinkbook-tof --status` | Check access to both ToF channels |
| `./thinkbook-tof --live` | Show the distance to a person, the nearest zone and a 4 × 4 depth map in centimeters |
| `./thinkbook-tof` | Stream presence and distance readings |
| `./thinkbook-tof --zones` | Show all 16 distances in millimeters, in report order |
| `./thinkbook-tof --once` | Take one presence reading and exit |
| `./thinkbook-tof --zones --once --json` | Print one depth frame with confidence values for each zone |
| `./thinkbook-light --status` | Locate the ambient light sensor |
| `./thinkbook-light` | Read ambient light in lux |
| `./thinkbook-light --live` | Show the current reading, a 30-second graph and summary statistics |
| `./thinkbook-light --json` | Print one ambient light reading as JSON |
| `./thinkbook-kbd` | Test the keyboard backlight and monitor two ISH channels |
| `./thinkbook-camera status` | Check camera paths and preview status |
| `./thinkbook-camera rgb` | Preview the color camera at 1920 × 1080 and 30 fps |
| `./thinkbook-camera ir` | Preview the infrared camera with illumination at 640 × 360 and 15 fps |
| `./thinkbook-camera stop` | Close the camera preview started by this tool |

Press **Esc** or **Q** to close a sensor or keyboard window. Press **Q** in
the camera preview before switching cameras. Use **Ctrl+C** to stop a
continuous reading in the terminal. `./thinkbook-camera stop` only affects camera
previews.

## Test the sensors

### Time of flight

Open **`./thinkbook-tof --live`** and move your hand toward the top bezel.
Lighter cells indicate closer objects. A dash in the window, a dot in the
terminal grid or `null` in JSON means there is no reliable distance for
that reading.

Use **`./thinkbook-tof --zones`** to measure the distance to your hand in
the terminal. Close the live window first because it holds both ToF
channels open exclusively. The presence channel tracks a person and may
keep reporting the previous estimate. The physical orientation of the grid
relative to the screen has yet to be verified.

### Ambient light

Open **`./thinkbook-light --live`**. Cover the sensor on the top bezel with
your hand for a few seconds, then uncover it. The graph should dip and
return to its previous level. The light tool requests two readings per second.
The minimum, maximum and range cover the time since launch or the last
click on **Reset readings**. Measurements stay in memory. The tool leaves
display brightness unchanged.

Lenovo firmware identifies the physical sensor as
`LIGHT_AMBIENTLIGHT_CAPELLA_CM32183_VISHAY` with model ID `32183`, matching the
[Capella CM32183](https://www.capellamicro.com.tw/EN/product_c.php?id=96&mode=14&search=).
The light tool reads the IIO attributes exposed by `hid_sensor_als` and calculates
illuminance in lux as `(raw + offset) × scale`.

### Keyboard backlight

Open **`./thinkbook-kbd`**. Click a button or press **0** for off, **1** for
low or **2** for high. The keyboard tool sets the level through `brightnessctl`
using the Linux LED device `platform::kbd_backlight`. The keyboard diagram
and history show the level read back from Linux.

**Test all levels** cycles through the levels at 1.5-second intervals and
restores the original brightness. Selecting a level manually stops the
cycle. **Restore level** returns to the initial setting. Closing the window
normally also restores that setting.

The two lower readings come from the ISH channels `Keyboard Lighting Mode`
(617) and `Dynamic KB Lighting` (777). The keyboard tool polls their values through
sysfs without writing to GPIO or enabling continuous reports. On the tested
laptop the values stayed at 1 and 0 while the keyboard brightness changed.
Their exact meaning is still unknown. A dash indicates an unavailable channel.

## Identifying the ToF sensor

The hub reports the family name `TMF882x`. The physical channel has the ID
`LUID:8502001422750082`. Its model field, `0x2275`, is `8821` in decimal.
The loaded Lenovo firmware contains a matching entry with
`ObjectType="Physical"`.

| Field | LUID value | Firmware value |
| --- | --- | --- |
| Sensor type (`SensorTypeId`) | `0x8502` | `34050` |
| Vendor (`VendorId`) | `0x0014` | `20` |
| Model (`ModelId`) | `0x2275` | `8821` |

Both sources describe the ISH configuration. They provide strong evidence
for the TMF8821. The available HID interface does not expose the chip
registers for an independent ID check. The 4 × 4 mode alone cannot
distinguish the TMF8821 from the TMF8828.

You can read the LUID while measurements are running.

```sh
python3 -B -c "import hub, tof; print(hub.feature(tof.devices()[tof.ZONES], 'feature-7-200307'))"
```

## ToF report format

The layouts below come from HID descriptors and live reports on the tested
laptop. They apply to the channel versions listed in the table.
Absolute distance accuracy has not been checked against a reference.

Linux `hid_sensor_custom` prepends a 16-byte little-endian header
(`<IQI` in Python) to each payload. It contains the HID usage
(`0x2000e1`), a 64-bit kernel timestamp in nanoseconds and the payload size
in bytes. The offsets below start at the first byte **after** this header.
All multibyte values are little-endian.

| Channel | Payload bytes | Decoding |
| --- | --- | --- |
| Both | 0–1 | Accept sensor state 2 and event 5 or 6 |
| Both | 2–25 | Skip 24 bytes of ISH timing data |
| `AMS_HUMAN_DETECT V3010` (34 bytes) | 26–29 | Distance in mm, unsigned 32-bit |
| Presence | 30–31 | Confidence and presence flag (0 or 1), one byte each |
| Presence | 32–33 | Expected tag `0x0226` |
| `AMS_TMF882X V30056` (128 bytes) | 26–89 | 16 unsigned 32-bit distances in mm |
| Zones | 90–121 | 16 unsigned 16-bit confidence values in the same order |
| Zones | 122–125 | Expected 32-bit value `7` |
| Zones | 126–127 | Expected tag `0x8502` |

`--json` prints one object per reading. ToF objects include `timestamp_ns`
and the raw `confidence` value or array. The two channels use different
confidence scales. A zero confidence value, a distance of zero or a distance
of 65535 mm or more yields `null` for that distance. The presence channel
also returns `null` for `distance_mm` when `present` is false.

## Sensor Hub setup

### Kernel compatibility

- **Linux 6.14** added [driver support for the Intel ISH controller](https://github.com/torvalds/linux/blob/v6.14/drivers/hid/intel-ish-hid/ipc/pci-ish.c#L65-L66)
  on this ThinkBook (PCI ID `8086:e445`). On Linux 6.14–6.19, try
  `./thinkbook-tof --status` first. If the hub already exposes the sensor channels,
  you can skip the firmware installer.
- **Linux 7.0** added [firmware lookup by product family](https://github.com/torvalds/linux/blob/v7.0/drivers/hid/intel-ish-hid/ishtp/loader.c#L273-L281).
  The filename generated by `ish21vh.py` includes this field. To load that
  file, use Linux 7.0 or later, or a distribution kernel with this change
  backported. An older loader can ignore the file even if installation succeeds.

These versions refer to the upstream kernel. They apply to the Sensor Hub
and its firmware. The USB camera previews work independently of the hub.

### Check the current firmware

On the tested 21VH the ISH controller has PCI ID `8086:e445` and subsystem
ID `17aa:385c`. The generic `ish_ptl.bin` failed to load with
`cmd 2 failed 10`. The working firmware reports base version `5.8.1.7785`
and project version `1.0.0.13558`.

```sh
uname -r
cat /sys/bus/pci/devices/0000:00:12.0/firmware/base_version
cat /sys/bus/pci/devices/0000:00:12.0/firmware/project_version
journalctl -k -b --grep='ISH loader'
./thinkbook-tof --status
```

If the hub already exposes both ToF channels, skip the firmware installation.
For permission errors, go straight to [Device access](#device-access).

### Get the ISH firmware from your Windows driver

If `./thinkbook-tof --status` already lists both ToF channels, skip this section.
Otherwise, check the [kernel requirements](#kernel-compatibility) first.
The [firmware helper](ish21vh.py) reads the image directly from the
Windows Driver Store. It supports the tested ThinkBook 21VH and Lenovo's
`IshHeciExtensionTemplate` package version `5.8.68.0` for `SUBSYS_385C17AA`.

Choose **one** of the following methods. Keep the driver files outside the
project directory. Run all Linux commands in the same terminal so the `winroot` variable stays set.

#### Option A — Read the Windows partition from Linux

Use `lsblk -o PATH,SIZE,FSTYPE,LABEL,MOUNTPOINTS` to identify the Windows
volume. If it is already mounted read-only, set `winroot` to its mount point.
Otherwise, replace the example device below with your Windows partition.
If the volume is encrypted or cannot be mounted read-only, use option B.

```sh
winroot=/run/thinkbook-windows-ro
sudo mkdir -p "$winroot"
sudo mount -o ro,nosuid,nodev,noexec /dev/nvme0n1p3 "$winroot"
```

#### Option B — Copy the driver package from Windows

1. In Windows, paste `%SystemRoot%\System32\DriverStore\FileRepository` into
   the File Explorer address bar.
2. Find the folder named `ishheciextensiontemplate.inf_amd64_803c4cf143ee3f1e`.
   Copy that entire folder, including its name and subfolders, to a removable
   drive under `ISH-export\Windows\System32\DriverStore\FileRepository\`.
   Create these parent folders if needed.
3. In Linux, mount the drive and set `winroot` to the directory that contains
   the copied `Windows` folder. Adjust the example path to your mount point.

```sh
winroot="/media/$USER/USB/ISH-export"
```

#### Verify the package

Both methods should give you the following layout under `$winroot`.

```text
Windows/System32/DriverStore/FileRepository/
└── ishheciextensiontemplate.inf_amd64_803c4cf143ee3f1e/
    ├── IshHeciExtensionTemplate.inf
    ├── IshHeciExtensionTemplate.cat
    └── FwImage/0004/iss_python_signed30056.bin
```

The verified image is **608,768 bytes**. Its SHA-256 digest is
`c3acb084edebd238ef0c1dd139efd596e350f00827656be0b72eabd5bdbbf025`.
The helper needs the INF and catalog files as well as the binary.

```sh
python3 -I ish21vh.py check --windows "$winroot"
```

`check` reads the DMI and PCI IDs, checks the package metadata and verifies
the image size and SHA-256 without writing files. If a file is missing,
check the path and capitalization above. A different folder suffix or
checksum may indicate a different driver build. Stop and verify that build
separately before proceeding.

#### Install the verified image

Only run the installer after `check` succeeds.

```sh
sudo python3 -I ish21vh.py install --windows "$winroot" --rebind
```

The helper places a copy under `/usr/lib/firmware/updates/intel/ish/` with
a filename specific to this SKU. It leaves the stock Intel image and BIOS
untouched. `--rebind` reconnects the driver only if the bound hub reports
base version `0.0.0.0` and there are no ISHTP devices. If the helper skips
that step, reboot to load the image.

If you mounted the Windows partition with `mount` in option A, run
`sudo umount "$winroot"` when finished. You can also unmount it after
a failed check. Linux no longer needs the source files after installation.
Repeat the [firmware checks](#check-the-current-firmware) to confirm the
running versions and the two ToF channels.

### Device access

The [udev rule](80-thinkbook-tof.rules) grants one group access to read
and enable the two tested ToF channels. **Replace `THINKBOOK_TOF_GROUP` in the `chgrp` line
with your own private group before installing the rule.** Run `id -gn` to
check your primary group. All members of the selected group will have access.

```sh
udevadm verify 80-thinkbook-tof.rules
sudo install -m 0644 80-thinkbook-tof.rules /etc/udev/rules.d/
sudo udevadm control --reload
sudo udevadm trigger --action=change --subsystem-match=platform --sysname-match='HID-SENSOR-2000e1.*.auto' --settle
./thinkbook-tof --status
./thinkbook-tof --once
```

Device numbers can change. The ToF tool identifies the channels by their
controller and HID names. No background service polls the sensors.
If a process exits through `SIGKILL`, it cannot disable its channel.
After confirming that no reader is using it, you can write `0` to that
channel's `enable_sensor` file in sysfs.

### Rollback

Stop all measurements first. If you installed both the local image and the
udev rule, remove them with the commands below. On the next boot Linux will
use the system firmware again. Both sensors may become unavailable.

```sh
sudo python3 -I ish21vh.py remove
sudo rm /etc/udev/rules.d/80-thinkbook-tof.rules
sudo udevadm control --reload
```

## Offline tests

Run these checks from the project directory. They do not access the sensors.

```sh
python3 -B -m unittest -v
udevadm verify 80-thinkbook-tof.rules
```

## References

- [Linux ISH firmware selection](https://github.com/torvalds/linux/blob/master/drivers/hid/intel-ish-hid/ishtp/loader.c)
- [Linux custom HID sensor interface](https://github.com/torvalds/linux/blob/master/drivers/hid/hid-sensor-custom.c)
- [ams OSRAM TMF882x datasheet](https://look.ams-osram.com/m/52236c476132a095/original/TMF882X-DS000693.pdf)
