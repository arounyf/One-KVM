#!/usr/bin/env python3
"""Generate One-KVM 1080p / 2K / 4K30 / 4K60 EDID presets (512 hex chars, 256 bytes).

模式清单：
  - 基础 Established：640x480@60, 800x600@60, 1024x768@60
  - 8 个 Standard Timing：1280x800, 1280x960, 1280x1024, 1440x900,
    1600x900, 1600x1200, 1680x1050, 1920x1200（均为 60Hz）
  - CTA Video Data Block：480p/576p/720p50/60/1080p24/25/30/50/60
  - 4K30（RK628/R66）：3840x2160@24/25/30（首选 4K30 297MHz，去掉 4K50/60 与 4K60 420）
  - 4K60（rk_hdmirx/RK3588）：首选 3840x2160@60 594MHz，Max TMDS 600MHz + SCDC
每个块校验和为 0。
"""
import sys

# Base 0..34 from existing presets (header, mfg ONK, product/serial, size/gamma/color)
BASE_PREFIX = {
    'one-kvm-1080p': bytes.fromhex('00ffffffffffff003dcb0100010000000124010380341d782acd25a3574b9f270d5054'),
    'one-kvm-2k':    bytes.fromhex('00ffffffffffff003dcb0100010000000124010380341d782acd25a3574b9f270d5054'),
    'one-kvm-4k':    bytes.fromhex('00ffffffffffff003dcb01000100000001240103807844780acf74a3574cb02309484c'),
    'one-kvm-4k60':  bytes.fromhex('00ffffffffffff003dcb01000100000001240103807844780acf74a3574cb02309484c'),
}
assert all(len(v) == 35 for v in BASE_PREFIX.values())

STANDARD_TIMINGS = [
    (1280, 16, 10, 60),  # 1280x800
    (1280, 5, 4, 60),    # 1280x1024
    (1280, 4, 3, 60),    # 1280x960
    (1440, 16, 10, 60),  # 1440x900
    (1600, 16, 9, 60),   # 1600x900
    (1600, 4, 3, 60),    # 1600x1200
    (1680, 16, 10, 60),  # 1680x1050
    (1920, 16, 10, 60),  # 1920x1200
]

def st_bytes():
    out = bytearray()
    aspect_bits = {(16, 10): 0, (4, 3): 1, (5, 4): 2, (16, 9): 3}
    for w, aw, ah, rate in STANDARD_TIMINGS:
        b0 = (w // 8) - 31
        b1 = (aspect_bits[(aw, ah)] << 6) | (rate - 60)
        out += bytes([b0 & 0xff, b1 & 0xff])
    return bytes(out)

ESTABLISHED = bytes([0x21, 0x08, 0x00])  # 640x480@60, 800x600@60, 1024x768@60

DTD_1080P = bytes.fromhex('023a801871382d40582c450008222100001e')
DTD_2K = bytes.fromhex('565e00a0a0a029503020350008222100001e')
# 4K30: 4K60 DTD same blanking, pixel clock 594MHz -> 297MHz
DTD_4K30 = bytes.fromhex('04740030f2705a80b0588a00c48e2100001e')
# 4K60: 3840x2160@60, pixel clock 594MHz
DTD_4K60 = bytes.fromhex('08e80030f2705a80b0588a00c48e2100001e')
# 2560x1440@59.95 DTD from 4K preset
DTD_2K_ALT = bytes.fromhex('565e00a0a0a029503020350050120000001e')
DUMMY = bytes.fromhex('000000100000000000000000000000000000')
NAME = bytes.fromhex('000000fc004f6e652d4b564d0a2020202020')

def range_desc(min_v=24, max_v=75, min_h=15, max_h=90, max_pclk_10mhz=30):
    return bytes([0, 0, 0, 0xfd, 0x00, min_v, max_v, min_h, max_h,
                  max_pclk_10mhz, 0x00, 0x0a, 0x20, 0x20, 0x20, 0x20, 0x20, 0x20])

def vdb(vics):
    return bytes([0x40 | len(vics)]) + bytes(vics)

VSDB_MAX_TMDS = {
    'one-kvm-1080p': bytes.fromhex('67030c0010000044'),  # 340MHz
    'one-kvm-2k':    bytes.fromhex('67030c0010000031'),  # 245MHz
}

# 4K preset: keep original HDMI VSDB (HDMI VIC 1/2/3) / HDMI Forum / audio etc.
VSDB_4K_HDMI = bytes.fromhex('6d030c0010000044200060030201')
VSDB_4K_HDMI_FORUM = bytes.fromhex('67d85dc40144c000')
VSDB_4K60_HDMI = bytes.fromhex('6d030c0010000078200060030201')       # Max TMDS 600MHz
VSDB_4K60_HDMI_FORUM = bytes.fromhex('67d85dc40178c000')              # 600MHz + SCDC + RR
AUDIO_4K = bytes.fromhex('23090707')
SPEAKER_4K = bytes.fromhex('83010000')
COLORIMETRY_4K = bytes.fromhex('e3050301')
VCDB_4K = bytes.fromhex('e200cb')

CEA_VICS = [16, 31, 34, 32, 33, 4, 19, 1, 3, 18]
CEA_VICS_4K = CEA_VICS + [93, 94, 95]
CEA_VICS_4K60 = CEA_VICS + [93, 94, 95, 96, 97]

def checksum(block128):
    assert len(block128) == 128
    out = bytearray(block128)
    out[127] = (-sum(out[:127])) & 0xff
    return bytes(out)

def build(name):
    base = bytearray(128)
    base[0:35] = BASE_PREFIX[name]
    base[35:38] = ESTABLISHED
    base[38:54] = st_bytes()
    if name == 'one-kvm-1080p':
        descs = DTD_1080P + DUMMY + range_desc(24, 75, 15, 90, 30) + NAME
    elif name == 'one-kvm-2k':
        descs = DTD_2K + DUMMY + range_desc(24, 75, 15, 90, 30) + NAME
    elif name == 'one-kvm-4k':
        descs = DTD_4K30 + DTD_2K_ALT + range_desc(24, 75, 15, 140, 34) + NAME
    else:
        descs = DTD_4K60 + DTD_2K_ALT + range_desc(24, 75, 15, 140, 60) + NAME
    assert len(descs) == 72
    base[54:126] = descs
    base[126] = 1  # one CTA extension
    base = checksum(base)

    cta = bytearray(128)
    cta[0] = 0x02
    cta[1] = 0x03
    blocks = bytearray()
    if name == 'one-kvm-4k':
        blocks += vdb(CEA_VICS_4K)
        blocks += AUDIO_4K + SPEAKER_4K
        blocks += VSDB_4K_HDMI + VSDB_4K_HDMI_FORUM
        blocks += COLORIMETRY_4K + VCDB_4K
        flags = 0xc0  # underscan + basic audio
    elif name == 'one-kvm-4k60':
        blocks += vdb(CEA_VICS_4K60)
        blocks += AUDIO_4K + SPEAKER_4K
        blocks += VSDB_4K60_HDMI + VSDB_4K60_HDMI_FORUM
        blocks += COLORIMETRY_4K + VCDB_4K
        flags = 0xc0
    else:
        blocks += vdb(CEA_VICS)
        blocks += VSDB_MAX_TMDS[name]
        flags = 0x80
    dtd_off = 4 + len(blocks)
    cta[2] = dtd_off
    cta[3] = flags
    cta[4:4 + len(blocks)] = blocks
    assert 4 + len(blocks) <= 127
    cta = checksum(cta)
    edid = base + cta
    assert len(edid) == 256
    return edid.hex()

if __name__ == '__main__':
    for name in ('one-kvm-1080p', 'one-kvm-2k', 'one-kvm-4k', 'one-kvm-4k60'):
        print(name, build(name))
