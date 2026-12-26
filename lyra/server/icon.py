"""L'icône de Lyrathek, en SVG et en PNG."""


_PNG = {}


def icon_png(size):
    """Icône PNG (étoile de Lyrathek), dessinée une fois sans dépendance."""
    if size in _PNG:
        return _PNG[size]
    import struct
    import zlib
    star = [(50, 14), (57, 39), (82, 46), (57, 53), (50, 78), (43, 53), (18, 46), (43, 39)]

    def inside(x, y):
        c = False
        for (x1, y1), (x2, y2) in zip(star, star[1:] + star[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                c = not c
        return c
    bg, fg = (37, 39, 44), (255, 216, 135)
    k = 100 / size
    rows = bytearray()
    for j in range(size):
        rows.append(0)
        for i in range(size):
            hit = sum(inside((i + dx) * k, (j + dy) * k) for dx in (.25, .75) for dy in (.25, .75)) / 4
            rows.extend(round(b + (f - b) * hit) for b, f in zip(bg, fg))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))
    _PNG[size] = png
    return png


ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<rect width="100" height="100" rx="20" fill="#25272c"/>'
        '<path d="M50 14l7 25 25 7-25 7-7 25-7-25-25-7 25-7z" fill="#ffd887"/>'
        '</svg>')
