"""A proportional plot of source station coordinates, with no basemap or projection."""
import math


def station_distribution(connection):
    points = [(row[0], row[1]) for row in connection.execute("SELECT x, y FROM Stop")
              if row[0] is not None and row[1] is not None
              and math.isfinite(row[0]) and math.isfinite(row[1])]
    if not points:
        return {"path": "", "count": 0}
    xs, ys = zip(*points)
    width, height, pad = 760, 420, 28
    scale = min((width - 2 * pad) / max(max(xs) - min(xs), 1),
                (height - 2 * pad) / max(max(ys) - min(ys), 1))
    offset_x = (width - (max(xs) - min(xs)) * scale) / 2
    offset_y = (height - (max(ys) - min(ys)) * scale) / 2
    path = " ".join(f"M{offset_x + (x-min(xs))*scale:.1f},{height-offset_y-(y-min(ys))*scale:.1f}h.1"
                    for x, y in points)
    return {"path": path, "count": len(points)}
