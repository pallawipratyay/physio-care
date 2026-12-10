from pathlib import Path
import struct
import zlib

files = [
    ('backpain.png', (59, 130, 246)),
    ('exercisetherapy.png', (20, 184, 166)),
    ('homevisit.png', (139, 92, 246)),
    ('manual.png', (245, 158, 11)),
    ('neckpain.png', (239, 68, 68)),
    ('shoulderpain.png', (34, 197, 94)),
    ('sports.png', (15, 118, 110)),
    ('post surgery.png', (124, 58, 237)),
]

out_dir = Path('static/images')
out_dir.mkdir(exist_ok=True)


def write_png(path, color):
    width, height = 800, 520
    color_bytes = bytes(color)
    raw = bytearray()
    for _ in range(height):
        raw.append(0)
        for _ in range(width):
            raw.extend(color_bytes)

    def chunk(chunk_type, data):
        return struct.pack('>I', len(data)) + chunk_type + data + struct.pack('>I', zlib.crc32(chunk_type + data) & 0xFFFFFFFF)

    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    png = bytearray(b'\x89PNG\r\n\x1a\n')
    png.extend(chunk(b'IHDR', ihdr))
    png.extend(chunk(b'IDAT', zlib.compress(raw, 9)))
    png.extend(chunk(b'IEND', b''))
    path.write_bytes(png)

for name, color in files:
    write_png(out_dir / name, color)

print(f'created {len(files)} images')
