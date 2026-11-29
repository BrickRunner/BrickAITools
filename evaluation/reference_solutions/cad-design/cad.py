"""Fixture-only geometry reference, not a certified manufacturing drawing."""


def build_bracket():
    edges = [((0,0),(100,0)),((100,0),(100,60)),((100,60),(0,60)),((0,60),(0,0))]
    holes = [{"x_mm":20,"y_mm":30,"diameter_mm":10},{"x_mm":80,"y_mm":30,"diameter_mm":10}]
    lines = ["0","SECTION","2","HEADER","9","$INSUNITS","70","4","0","ENDSEC",
             "0","SECTION","2","ENTITIES"]
    for start,end in edges:
        lines += ["0","LINE","8","0","10",str(start[0]),"20",str(start[1]),
                  "11",str(end[0]),"21",str(end[1])]
    for hole in holes:
        lines += ["0","CIRCLE","8","0","10",str(hole["x_mm"]),
                  "20",str(hole["y_mm"]),"40",str(hole["diameter_mm"]/2)]
    lines += ["0","ENDSEC","0","EOF"]
    return {"units":"mm","axes":{"x":"right","y":"up","z":"through thickness"},
            "width_mm":100,"height_mm":60,"thickness_mm":8,"holes":holes,
            "min_ligament_mm":6,"dxf":"\n".join(lines)+"\n"}
