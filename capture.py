"""Boot the existing 470-reader build, verify the first refresh and save it."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

from elftools.elf.elffile import ELFFile

from panel import FRAME_BYTES, PANEL_ARGS, decode

ROOT = Path(__file__).resolve().parent
TIMEOUT = 60


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def merge(build, out):
    profile = (build / "board-profile.txt").read_text().strip()
    require(profile in ("470-reader", "470-reader-single"),
            "Expected the 470-reader or 470-reader-single build directory")
    expected_offset = 0x20000 if profile == "470-reader-single" else 0x80000
    args = json.loads((build / "flasher_args.json").read_text())
    require(args["extra_esptool_args"]["chip"] == "esp32s31"
            and args["flash_settings"]["flash_size"] == "16MB"
            and int(args["app"]["offset"], 0) == expected_offset, f"Unexpected {profile} layout")
    app = build / args["app"]["file"]
    elf = app.with_suffix(".elf")
    # ESP-IDF app descriptor at offset 0x20, app_elf_sha256 at +0x90.
    with app.open("rb") as f:
        header = f.read(0xd0)
    require(header[0x20:0x24] == bytes.fromhex("3254cdab")
            and header[0xb0:0xd0].hex() == sha256(elf), "BIN and ELF do not match")
    flash = out / "reader.bin"
    subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32s31",
                    "merge-bin", "-o", flash, "--pad-to-size", "16MB", "@flash_args"],
                   cwd=build, check=True)
    require(flash.stat().st_size == 16 * 1024 * 1024, "Unexpected flash size")
    with flash.open("rb") as f:
        f.seek(expected_offset)
        require(f.read(app.stat().st_size) == app.read_bytes(), "Unexpected app in merged image")
    return flash, elf


def symbols(elf):
    # Keep the compiler's LTO suffixes out of the capture protocol.
    names = {"app_main": "app_main", "Draw": "_ZL4DrawP19EpdiyHighlevelState",
             "epd_poweroff": "epd_poweroff", "state": "s_hl", "startup": "_ZL13startup_frame",
             "sequence": "_ZL16drawing_sequence"}
    prefixes = tuple(names.values())
    found = {}
    with elf.open("rb") as f:
        table = ELFFile(f).get_section_by_name(".symtab")
        require(table is not None, "Need an unstripped firmware ELF")
        for sym in table.iter_symbols():
            if not sym["st_size"] or not sym.name.startswith(prefixes):
                continue
            base = sym.name.split(".", 1)[0]
            for key, name in names.items():
                if base == name or (key == "Draw" and base.startswith(name)):
                    require(key not in found, f"Ambiguous symbol {name}")
                    found[key] = sym["st_value"]
    require(found.keys() == names.keys(), f"Missing symbols: {names.keys() - found.keys()}")
    return found


def gdb_binary():
    if os.environ.get("GDB"):
        return os.environ["GDB"]
    tools = Path(os.environ.get("IDF_TOOLS_PATH", Path.home() / ".espressif"))
    for suffix in ("-no-python", ""):
        name = "riscv32-esp-elf-gdb" + suffix
        if path := shutil.which(name):
            return path
        paths = sorted(tools.glob(f"tools/riscv32-esp-elf-gdb/*/*/bin/{name}"))
        if paths:
            return paths[-1]
    raise RuntimeError("Set GDB to the ESP-IDF riscv32-esp-elf-gdb executable")


def probe(s, port):
    def stop(key):
        return f"""tbreak *{s[key]:#x}
continue
if $pc != {s[key]:#x}
  quit 1
end
printf "{key} pc=0x%x\\n", $pc"""

    def frame(name, offset):
        # The first two RV32 words in EpdiyHighlevelState are front_fb, back_fb.
        # GDB dump splits arguments at whitespace, including inside casts.
        ptr = f"(*(unsigned*){s['state'] + offset:#x})"
        return f"""printf "{name} address=0x%x\\n", {ptr}
if {ptr} < 0x50000000 || {ptr} > 0x51000000 - {FRAME_BYTES}
  quit 1
end
dump binary memory {name}.raw {ptr} ({ptr}+{FRAME_BYTES})"""

    return f"""set confirm off
set pagination off
set architecture riscv:rv32
set tcp connect-timeout 5
target remote 127.0.0.1:{port}
{stop('app_main')}
{stop('Draw')}
printf "drawing_sequence=%u\\n", *(unsigned int*){s['sequence']:#x}
if *(unsigned int*){s['sequence']:#x} != 1 || *(unsigned char*){s['startup']:#x} != 1
  quit 1
end
{frame('front', 0)}
{stop('epd_poweroff')}
printf "startup_frame=%u\\n", *(unsigned char*){s['startup']:#x}
if *(unsigned char*){s['startup']:#x} != 0
  quit 1
end
{frame('back', 4)}
detach
"""


def run_emu(command, elf, out, debug):
    if debug:
        gdb = gdb_binary()
        addresses = symbols(elf)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        (out / "probe.gdb").write_text(probe(addresses, port))
        command += [*PANEL_ARGS, "--gdb", str(port), "--gdb-halt",
                    "--exit-on", "board ready display=ok"]
    else:
        command += ["--exit-on", "Returned from app_main()"]

    with (out / "uart.log").open("wb") as log:
        proc = subprocess.Popen(command, cwd=out, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT)
        try:
            if debug:
                with (out / "gdb.log").open("wb") as trace:
                    result = subprocess.run(
                        [gdb, "-nx", "-batch", "-e", elf, "-x", "probe.gdb"],
                        cwd=out, stdout=trace, stderr=subprocess.STDOUT, timeout=TIMEOUT,
                    )
                print((out / "gdb.log").read_text())
                result.check_returncode()
            require(proc.wait(timeout=TIMEOUT) == 0, "esp-emu failed")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def verify(out, debug):
    log = (out / "uart.log").read_text(errors="replace")
    markers = ["Loaded app from partition at offset 0x80000", "Calling app_main()", "Main: Board bring-up"]
    if debug:
        markers += ["PMIC detected SY7636A", "ready native=1216x684",
                    "LVGL home ready", "board ready display=ok"]
    else:
        markers += ["TCA9555 not found", "Panel PMIC not ready", "startup incomplete", "Returned from app_main()"]
    for marker in markers:
        require(marker in log, f"Missing UART marker: {marker}")
        print(next(line for line in log.splitlines() if marker in line))
    if debug:
        save_frame(out)


def save_frame(out):
    front = (out / "front.raw").read_bytes()
    back = (out / "back.raw").read_bytes()
    require(front == back, "Frame changed between Draw and epd_poweroff")
    image = decode(back)
    require(image.getextrema() == (0, 255), "First frame lacks black or white pixels")
    path = out / "first-frame.png"
    image.save(path)
    print(f"Verified {len(back)} bytes, SHA-256 {sha256(out / 'back.raw')}\n{path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["baseline", "capture"])
    parser.add_argument("--build", type=Path, required=True)
    args = parser.parse_args()
    out = ROOT / "out" / args.mode
    out.mkdir(exist_ok=True, parents=True)
    for name in ("front.raw", "back.raw", "first-frame.png", "uart.log", "gdb.log", "probe.gdb"):
        (out / name).unlink(missing_ok=True)
    print(f"Experiment directory: {out}", flush=True)
    debug = args.mode == "capture"
    flash, elf = merge(args.build.resolve(), out)
    print(f"ELF SHA-256 {sha256(elf)}\nFlash SHA-256 {sha256(flash)}", flush=True)
    emu = Path(os.environ.get("ESP_EMU_PATH", ROOT / ".tools/esp-emu")).resolve()
    command = [emu, "--chip", "esp32s31", "--firmware", flash, "--elf", elf,
               "--psram-size", "16M", "--net", "user,restrict=yes,net=10.0.2.0/24",
               "--timeout", f"{TIMEOUT}s", "--log-color", "never"]
    run_emu(command, elf, out, debug)
    verify(out, debug)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Experiment failed: {exc}")
