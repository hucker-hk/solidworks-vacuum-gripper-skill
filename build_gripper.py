# -*- coding: utf-8 -*-
"""
ABB 机器人真空吸盘（抓取仿真工具）建模 + 导出脚本
==================================================================
输入三个参数：机器人型号 / 工件长宽高 / 吸盘形状（方形·圆形·十字夹爪）
输出：当前用户桌面或 --out-dir 中的同名 .sat 与 .sldprt，以及 TCP 和核验结果。

基准组合：IRB2600 + 400×400×100 + 方形 -> 380×380 吸盘 / 240×240 支架 / TCP(0,0,+45)。
本机建模和接口的验证记录见 SKILL.md。

用法：
    python build_gripper.py IRB2600_12_165_C_01 400,400,100 square
    python build_gripper.py IRB2600 400x400x100 round
    python build_gripper.py IRB4400_60_196 400,400,100 cross
"""
import argparse
import sys
import os
import re
import glob
import math
import json
import tempfile
from pathlib import Path

import pythoncom
import pywintypes
import win32com.client
from win32com.client import VARIANT
from win32com.shell import shell, shellcon

MM = 0.001  # meters per mm

# ---------------------------------------------------------------------------
# 法兰接口映射（ABB 机器人机械接口，ISO 9409-1）
# 字段：型号/变体, 连接座外径, 螺孔数, 螺孔通径, 节圆直径, 中心避让径, 沉孔深, 是否已有实测记录
# 仅 "IRB2600" 一项在本机实测验证；其余按 ISO 9409-1 / ABB 图纸数据，未实测。
# ---------------------------------------------------------------------------
FLANGE_MAP = [
    ("IRB4400/60", 125.0, 6, 11.0, 100.0, 63.0, 8.0, False),
    ("IRB4400/L10", 63.0, 6, 6.5, 50.0, 31.5, 7.0, False),
    ("IRB2600ID", 100.0, 6, 9.0, 80.0, 55.0, 10.0, False),
    ("IRB2600",   63.0, 6, 6.5, 50.0, 31.5, 6.0, True),
    ("IRB2400",   63.0, 6, 6.5, 50.0, 31.5, 6.0, False),
    ("IRB1660ID", 50.0, 4, 6.5, 40.0, 25.0, 5.0, False),
    ("IRB1600",   50.0, 4, 6.5, 40.0, 25.0, 5.0, False),
    ("IRB140",    50.0, 4, 6.5, 40.0, 25.0, 5.0, False),
    ("IRB1410",   50.0, 4, 6.5, 40.0, 25.0, 5.0, False),
    ("IRB1300",   50.0, 4, 6.5, 40.0, 25.0, 5.0, False),
    ("IRB120",    40.0, 4, 5.5, 31.5, 20.0, 5.0, False),
    ("IRB1200",   40.0, 4, 5.5, 31.5, 20.0, 5.0, False),
    ("IRB1100",   40.0, 4, 5.5, 31.5, 20.0, 5.0, False),
]

# 固定几何参数（本次验证沿用）
ADAPTER_H = 12.0      # 法兰连接座厚度
BRACKET_H = 10.0      # 方/圆支架厚度
CROSS_BRACKET_H = 15.0  # 十字夹爪支架厚度
CUP_PLATE_H = 15.0    # 吸盘板厚
CUP_SEAL_H = 8.0      # 密封唇高
CUP_H = CUP_PLATE_H + CUP_SEAL_H  # 23
INSET = 10.0          # 吸盘相对工件顶面每边内缩
SEAL_W = 20.0         # 方/圆密封唇宽
CROSS_SEAL_W = 15.0   # 十字夹爪吸盘密封唇宽
PORT_D = 20.0         # 真空接口直径
PORT_H = 15.0         # 真空接口深度（从腔底到背面）


def find_template():
    """查找 GB 零件模板（毫米），优先 gb_part.prtdot，其次 Part.prtdot。"""
    roots = [r"C:\ProgramData\SolidWorks", r"C:\ProgramData\SolidWorks Corp"]
    for root in roots:
        if not os.path.isdir(root):
            continue
        for pat in ("SOLIDWORKS *\\templates\\gb_part.prtdot",
                    "SOLIDWORKS *\\templates\\Part.prtdot",
                    "*\\templates\\gb_part.prtdot"):
            hits = glob.glob(os.path.join(root, pat))
            if hits:
                return hits[0]
    return None


def match_flange(robot_model):
    """识别完整型号族，保留 ABB 型号中用分隔符连接的变体。"""
    ru = robot_model.strip().upper()
    match = re.fullmatch(r"(?:ABB[ _-]+)?IRB[ _-]*(\d+)(?:[ _-]*(ID|L))?"
                         r"((?:[ _/-]+(?:\d+\.\d+|[A-Z0-9]+))*)", ru)
    family = None
    if match:
        suffix = match[2] or ""
        family = "IRB" + match[1] + suffix
        if match[1] == "4400":
            fields = match[3].lstrip(" _/-")
            variant = re.fullmatch(r"(60|L10|10)(?:[ _/-]+(?:\d+(?:\.\d+)?|C))*", fields)
            if not variant or suffix == "ID" or (suffix == "L" and variant[1] != "10"):
                raise ValueError("IRB4400 的法兰随变体变化，请指定 IRB4400/60 或 IRB4400/L10。")
            family = "IRB4400/60" if variant[1] == "60" else "IRB4400/L10"
    for prefix, outer_d, n, hole_d, pcd, pilot_d, pilot_h, verified in FLANGE_MAP:
        if family == prefix:
            return dict(outer_d=outer_d, n=n, hole_d=hole_d, pcd=pcd,
                        pilot_d=pilot_d, pilot_h=pilot_h,
                        verified=verified, matched=prefix)
    raise ValueError(f"无法识别机器人型号 {robot_model!r}。支持的型号族：" +
                     "、".join(row[0] for row in FLANGE_MAP))


def design(flange, L, W, H, shape):
    """由工件顶面与形状计算工具尺寸（mm）。工件高度 H 不影响工具几何，仅作报告。"""
    base = min(L, W)
    if shape == "cross":
        cup_d = max(round(base * 0.25 / 5.0) * 5.0, 40.0)          # 单吸盘直径
        cup_pos = math.floor((base / 2.0 - cup_d / 2.0 - INSET) / 5.0) * 5.0
        if cup_pos * math.sqrt(2) <= cup_d:
            raise ValueError(f"短边 {base:g} mm 无法布置四个独立的 Ø{cup_d:g} 吸盘并保留每边 {INSET:g} mm 内缩。")
        arm_w = max(round(cup_d * 0.4 / 5.0) * 5.0, 20.0)          # 十字臂宽
        chamber = cup_d - 2 * CROSS_SEAL_W                          # 单吸盘真空腔
        tcp_z = ADAPTER_H + CROSS_BRACKET_H + CUP_H
        return dict(shape="cross", cup_d=cup_d, cup_pos=cup_pos, arm_w=arm_w,
                    chamber=chamber, tcp_z=tcp_z)
    cup = base - 2 * INSET
    chamber = cup - 2 * SEAL_W
    if chamber <= PORT_D:
        raise ValueError(f"短边 {base:g} mm 放不下每边 {INSET:g} mm 内缩、{SEAL_W:g} mm 密封唇和 Ø{PORT_D:g} 真空接口。")
    bracket = max(round(cup * 0.63 / 5.0) * 5.0, flange["outer_d"] + 30.0)
    lite_d = min(50.0, bracket * 0.25)
    lite_off = round(bracket * 0.333 / 5.0) * 5.0
    # 孔必须完整落在腔内，背面出口须避开方形支架。
    port_min = (bracket + PORT_D) / 2.0
    port_max = (chamber - PORT_D) / 2.0
    port_x = 0.0
    if port_min < port_max:
        preferred = chamber / 2.0 - 20.0
        port_y = preferred if port_min < preferred < port_max else (port_min + port_max) / 2
    elif shape == "square" and bracket / 2 + PORT_D / (2 * math.sqrt(2)) < port_max:
        # 沿 45° 使孔边到腔壁与支架角点的净距相等。
        port_x = port_y = (chamber / 2 + math.sqrt(2) * bracket / 2) / (1 + math.sqrt(2))
    else:
        raise ValueError(f"短边 {base:g} mm 的工件在当前设计下无法容纳背面接口："
                         f"腔宽 {chamber:g} mm、支架宽 {bracket:g} mm、接口 Ø{PORT_D:g} mm。")
    tcp_z = ADAPTER_H + BRACKET_H + CUP_H
    return dict(shape=shape, cup=cup, chamber=chamber, bracket=bracket,
                lite_d=lite_d, lite_off=lite_off, port_off=port_y,
                port_xy=(port_x, port_y), tcp_z=tcp_z)


# ---------------------------------------------------------------------------
# 建模（已验证的 COM 调用序列，勿改动关键细节）
# ---------------------------------------------------------------------------
def build(model, flange, d, shape):
    NOTHING = VARIANT(pythoncom.VT_DISPATCH, None)
    skm = model.SketchManager
    fm = model.FeatureManager
    step = "法兰连接座"

    def start_sketch():
        skm.InsertSketch(True)
        if skm.ActiveSketch is None:
            raise RuntimeError(f"{step}：无法打开草图。")

    def face_sketch(name, x, y, z):
        nonlocal step
        step = name
        if not model.Extension.SelectByID2("", "FACE", x, y, z, False, 0, NOTHING, 0):
            raise RuntimeError(f"{step}：未选中模型坐标 ({x/MM:g}, {y/MM:g}, {z/MM:g}) mm 处的面。")
        start_sketch()

    def required(obj, operation):
        if obj is None:
            raise RuntimeError(f"{step}：{operation}未生成。")
        return obj

    def circle(cx, cy, r, ox=0.0, oy=0.0):
        return required(skm.CreateCircle(cx + ox, cy + oy, 0.0, cx + ox + r, cy + oy, 0.0), "圆")

    def center_rect(hw, hh):
        return required(skm.CreateCenterRectangle(0.0, 0.0, 0.0, hw, hh, 0.0), "中心矩形")

    def boss(depth_m):
        return required(fm.FeatureExtrusion3(True, False, False, 0, 0, depth_m, 0.0,
            False, False, False, False, 0.0, 0.0,
            False, False, False, False, True, True, True, 0, 0, False), "拉伸")

    def cut(depth_m):
        return required(fm.FeatureCut3(True, False, False, 0, 0, depth_m, 0.0,
            False, False, False, False, 0.0, 0.0,
            False, False, False, False, False, True, True,
            False, False, False, 0, 0.0, False), "切除")

    m = lambda v: v * MM
    F = flange

    # ---- 通用：法兰连接座（圆盘） ----
    feat = model.FirstFeature
    while feat is not None:
        if feat.GetTypeName2 == "RefPlane":
            transform = feat.GetSpecificFeature2.Transform.ArrayData
            if abs(transform[8] - 1.0) < 1e-9 and abs(transform[11]) < 1e-9:
                break
        feat = feat.GetNextFeature
    if feat is None or not feat.Select2(False, 0):
        raise RuntimeError("法兰连接座：无法选中通过原点且法向为 +Z 的基准面。")
    start_sketch()
    circle(0, 0, m(F["outer_d"] / 2.0))
    boss(m(ADAPTER_H))

    if shape == "cross":
        # ---- 十字夹爪：十字支架 + 4 吸盘 ----
        cup_d, cup_pos = d["cup_d"], d["cup_pos"]
        # 在法兰顶面画十字的单一闭合外轮廓，避免两矩形重叠及第二次选面。
        face_sketch("十字支架", 0, 0, m(ADAPTER_H))
        tip, side = m(cup_pos), m(d["arm_w"] / 2.0)
        outline = [(-tip, -side), (-side, -side), (-side, -tip), (side, -tip),
                   (side, -side), (tip, -side), (tip, side), (side, side),
                   (side, tip), (-side, tip), (-side, side), (-tip, side)]
        for (x1, y1), (x2, y2) in zip(outline, outline[1:] + outline[:1]):
            required(skm.CreateLine(x1, y1, 0.0, x2, y2, 0.0), "十字轮廓线")
        boss(m(CROSS_BRACKET_H))
        # 3) 4 个圆形吸盘（同一草图一次拉伸）
        zb = m(ADAPTER_H + CROSS_BRACKET_H)
        face_sketch("四个吸盘", 0, 0, zb)
        for px, py in ((cup_pos, 0.0), (-cup_pos, 0.0), (0.0, cup_pos), (0.0, -cup_pos)):
            circle(m(px), m(py), m(cup_d / 2.0))
        boss(m(CUP_H))
        # 4) 法兰螺孔
        face_sketch("法兰螺孔", 0, 0, 0.0)
        pr = m(F["pcd"] / 2.0); hr = m(F["hole_d"] / 2.0)
        for i in range(F["n"]):
            a = math.radians(i * 360.0 / F["n"])
            circle(0, 0, hr, pr * math.cos(a), pr * math.sin(a))
        cut(m(ADAPTER_H))
        # 5) 中心定位沉孔
        face_sketch("中心定位沉孔", 0, 0, 0.0)
        circle(0, 0, m(F["pilot_d"] / 2.0)); cut(m(F["pilot_h"]))
        # 6) 4 个吸盘真空腔（先切腔）
        zt = m(ADAPTER_H + CROSS_BRACKET_H + CUP_H)
        face_sketch("四个真空腔", m(cup_pos), 0, zt)
        for px, py in ((cup_pos, 0.0), (-cup_pos, 0.0), (0.0, cup_pos), (0.0, -cup_pos)):
            circle(m(px), m(py), m(d["chamber"] / 2.0))
        cut(m(CUP_SEAL_H))
    else:
        # ---- 方形 / 圆形：平铺吸盘 ----
        is_round = (shape == "round")
        half_cup = m(d["cup"] / 2.0)
        half_chamber = m(d["chamber"] / 2.0)
        half_bracket = m(d["bracket"] / 2.0)
        # 2) 支架（方形，两种形状通用）
        face_sketch("方形支架", 0, 0, m(ADAPTER_H))
        center_rect(half_bracket, half_bracket); boss(m(BRACKET_H))
        # 3) 支架减重孔
        zb = m(ADAPTER_H + BRACKET_H)
        face_sketch("支架减重孔", 0, 0, zb)
        r = m(d["lite_d"] / 2.0); o = m(d["lite_off"])
        for sx in (-1, 1):
            for sy in (-1, 1):
                circle(0, 0, r, sx * o, sy * o)
        cut(m(BRACKET_H))
        # 4) 吸盘板（方 / 圆）
        face_sketch("吸盘板", 0, 0, zb)
        if is_round:
            circle(0, 0, half_cup)
        else:
            center_rect(half_cup, half_cup)
        boss(m(CUP_H))
        # 5) 法兰安装螺孔
        face_sketch("法兰螺孔", 0, 0, 0.0)
        pr = m(F["pcd"] / 2.0); hr = m(F["hole_d"] / 2.0)
        for i in range(F["n"]):
            a = math.radians(i * 360.0 / F["n"])
            circle(0, 0, hr, pr * math.cos(a), pr * math.sin(a))
        cut(m(ADAPTER_H))
        # 6) 中心定位沉孔
        face_sketch("中心定位沉孔", 0, 0, 0.0)
        circle(0, 0, m(F["pilot_d"] / 2.0)); cut(m(F["pilot_h"]))
        # 7) 真空腔（先切腔）
        zt = m(ADAPTER_H + BRACKET_H + CUP_H)
        face_sketch("真空腔", 0, 0, zt)
        if is_round:
            circle(0, 0, half_chamber)
        else:
            center_rect(half_chamber, half_chamber)
        cut(m(CUP_SEAL_H))
        # 8) 真空接口（再从腔底向下切到背面，避免与腔切除冲突）
        zf = m(ADAPTER_H + BRACKET_H + CUP_H - CUP_SEAL_H)
        port_x, port_y = (m(v) for v in d["port_xy"])
        face_sketch("真空接口", port_x, port_y, zf)
        # 选面点只用于定位面；圆心需显式转换到草图坐标。
        transform = skm.ActiveSketch.ModelToSketchTransform.ArrayData
        cx = (port_x * transform[0] + port_y * transform[3] + zf * transform[6]) * transform[12] + transform[9]
        cy = (port_x * transform[1] + port_y * transform[4] + zf * transform[7]) * transform[12] + transform[10]
        circle(cx, cy, m(PORT_D / 2.0))
        cut(m(PORT_H))

    model.ClearSelection2(True)
    if not model.ForceRebuild3(False):
        raise RuntimeError("SOLIDWORKS 完整重建失败。")


# ---------------------------------------------------------------------------
# 导出 + 核验
# ---------------------------------------------------------------------------
def save_copy(model, path):
    nothing = VARIANT(pythoncom.VT_DISPATCH, None)
    errors = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warnings = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    # Silent | Copy：不弹出保存对话框，也不把正在编辑的零件绑定到暂存路径。
    ok = model.Extension.SaveAs3(str(path), 0, 3, nothing, nothing, errors, warnings)
    if not ok or errors.value or not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"{path.suffix} 保存失败，error={errors.value}，warning={warnings.value}。")
    return warnings.value


def publish_pair(part, sat, out_dir):
    # 在 Windows 上 rename 遇到同名文件会失败。先取得零件名，SAT 最后发布。
    number = 0
    while True:
        number += 1
        stem = sat.stem if number == 1 else f"{sat.stem}_{number}"
        final_part = out_dir / (stem + ".sldprt")
        final_sat = out_dir / (stem + ".sat")
        if final_sat.exists():
            continue
        try:
            part.rename(final_part)
        except FileExistsError:
            continue
        try:
            sat.rename(final_sat)
        except FileExistsError:
            final_part.rename(part)
            continue
        except OSError:
            final_part.rename(part)
            raise
        return final_part, final_sat


def verify_sat(path):
    with path.open(encoding="latin-1") as fh:
        header = fh.readline().split()
        if not header or header[0] != "2200":
            raise RuntimeError(f"SAT 版本核验失败，文件头为 {header[:1]}，需要 2200。请在 SOLIDWORKS 的 ACIS 导出选项中选择 22.0。")
        fh.readline()  # 生成软件与时间
        unit = fh.readline().split()
        try:
            mm_per_unit = float(unit[0])
        except (ValueError, IndexError):
            raise RuntimeError("SAT 缺少有效的长度单位。") from None
        if mm_per_unit != 1:
            raise RuntimeError(f"SAT 长度单位为每单位 {mm_per_unit:g} mm，请将 ACIS 导出单位设置为毫米。")
        records = re.compile(r"^(?:-?\d+\s+)?(body|lump|shell|face)\s")
        counts = {"body": 0, "lump": 0, "shell": 0, "face": 0}
        ended = False
        for line in fh:
            line = line.strip()
            if not line:
                continue
            if ended:
                raise RuntimeError("SAT 结束标记后存在多余数据。")
            if line == "End-of-ACIS-data":
                ended = True
                continue
            record = records.match(line)
            if record:
                counts[record[1]] += 1
        if not ended:
            raise RuntimeError("SAT 文件不完整，缺少 End-of-ACIS-data 结束标记。")
        if counts["body"] != 1 or counts["lump"] != 1:
            raise RuntimeError(f"SAT 应含一个连续实体，实际 body={counts['body']}、lump={counts['lump']}。")
        if not counts["shell"] or not counts["face"]:
            raise RuntimeError("SAT 缺少实体外壳或面记录。")
    return header[0]


def solid_measurements(model):
    bodies = model.GetBodies2(0, False) or ()
    if len(bodies) != 1:
        raise RuntimeError(f"零件应包含 1 个实体，实际为 {len(bodies)} 个。")
    body = win32com.client.Dispatch(bodies[0])
    box_mm = []
    for sign in (-1.0, 1.0):
        for axis in range(3):
            direction = [0.0, 0.0, 0.0]
            direction[axis] = sign
            found, *point = body.GetExtremePoint(*direction)
            if not found:
                raise RuntimeError("无法测量实体在模型坐标系中的外形尺寸。")
            box_mm.append(point[axis] / MM)
    return model.GetMassProperties[3], box_mm


def check_import(sw, path, expected_volume, expected_box):
    error = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    doc = sw.LoadFile4(str(path), "r", VARIANT(pythoncom.VT_DISPATCH, None), error)
    if doc is None:
        raise RuntimeError(f"SOLIDWORKS 无法重新导入 SAT，错误码 {error.value}。")
    try:
        if error.value:
            raise RuntimeError(f"重新导入 SAT 失败，错误码 {error.value}。")
        volume, box = solid_measurements(doc)
        if not math.isclose(volume, expected_volume, rel_tol=2e-6):
            raise RuntimeError("重新导入的 SAT 与源零件体积不一致。")
        if any(abs(a - b) > 0.01 for a, b in zip(box, expected_box)):
            raise RuntimeError("重新导入的 SAT 与源零件在模型坐标系中的边界偏差超过 0.01 mm。")
    finally:
        sw.CloseDoc(doc.GetTitle)


def export_and_verify(model, out_dir, stem, sw):
    volume, box_mm = solid_measurements(model)
    with tempfile.TemporaryDirectory(prefix=".gripper-", dir=out_dir) as staging:
        part = Path(staging) / (stem + ".sldprt")
        sat = Path(staging) / (stem + ".sat")
        warnings = {"sat": save_copy(model, sat)}
        version = verify_sat(sat)
        warnings["sldprt"] = save_copy(model, part)
        # 用本次暂存目录的唯一名字重开，避免命中用户已打开的同名零件。
        check_path = sat.with_name(Path(staging).name.lstrip(".") + "-check.sat")
        sat.rename(check_path)
        check_import(sw, check_path, volume, box_mm)
        check_path.rename(sat)
        final_part, final_sat = publish_pair(part, sat, out_dir)
    return dict(sat=str(final_sat), sldprt=str(final_part), sat_version=version,
                sat_ok=True, bodies=1, box_mm=[round(v, 2) for v in box_mm], save_warnings=warnings)


SHAPES = {"square": "square", "方形": "square", "方": "square",
          "round": "round", "circle": "round", "圆形": "round", "圆": "round", "r": "round",
          "cross": "cross", "十字": "cross", "十字形": "cross", "十字夹爪": "cross",
          "夹爪": "cross", "x": "cross"}


def parse_dimensions(parts):
    fields = re.split(r"\s*[,，xX*×]\s*|\s+", " ".join(parts).strip())
    error = "请给出长、宽、高三个有限正数，单位 mm，例如 400,400,100。"
    if len(fields) != 3:
        raise ValueError(error)
    try:
        dims = tuple(float(field) for field in fields)
    except ValueError:
        raise ValueError(error) from None
    if not all(math.isfinite(v) and v > 0 for v in dims):
        raise ValueError(error)
    return dims


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成 ABB 真空吸盘仿真零件及 ACIS SAT 22.0。")
    parser.add_argument("robot", help="机器人型号，例如 IRB2600_12_165_C_01")
    parser.add_argument("dimensions", nargs="+", help="工件长、宽、高（mm）")
    parser.add_argument("shape", help="square / round / cross 或对应中文名称")
    parser.add_argument("--out-dir", type=Path, help="输出目录，默认使用当前用户的 Windows 桌面")
    args = parser.parse_args(argv)
    try:
        dims = parse_dimensions(args.dimensions)
        flange = match_flange(args.robot)
        shape = SHAPES.get(args.shape.strip().lower())
        if shape is None:
            raise ValueError(f"无法识别形状 {args.shape!r}。请选择方形、圆形或十字夹爪。")
        d = design(flange, *dims, shape)
    except (ValueError, OverflowError) as exc:
        parser.error(str(exc))

    template = find_template()
    if not template:
        raise RuntimeError("找不到 SOLIDWORKS 零件模板 gb_part.prtdot 或 Part.prtdot。")
    out_dir = args.out_dir or Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, 0, 0))
    out_dir = out_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    robot_name = re.sub(r"[^A-Z0-9_-]+", "_", args.robot.strip().upper())
    dim_name = "x".join(str(int(v)) if v.is_integer() else str(v) for v in dims)
    stem = f"{robot_name}_{dim_name}_{shape}"

    sw = win32com.client.Dispatch("SldWorks.Application")
    sw.Visible = True
    model = sw.NewDocument(template, 0, 0, 0)
    if model is None:
        raise RuntimeError(f"无法用模板 {template} 新建 SOLIDWORKS 零件。")
    build(model, flange, d, shape)
    result = export_and_verify(model, out_dir, stem, sw)

    result.update(tcp=(0.0, 0.0, d["tcp_z"]), orientation=(1, 0, 0, 0),
                  robot=args.robot, flange=flange["matched"], dimensions_mm=dims, design=d)
    print("吸盘工具生成完成")
    status = "已有实测记录" if flange["verified"] else "接口尺寸未实测"
    print(f"法兰接口 {flange['matched']}（{status}），外径 Ø{flange['outer_d']:g} mm，"
          f"{flange['n']} × Ø{flange['hole_d']:g} 通孔，节圆 Ø{flange['pcd']:g} mm。")
    print(f"工件 {dim_name} mm，吸盘形状 {shape}。")
    if shape == "cross":
        print(f"4 个 Ø{d['cup_d']:g} mm 吸盘，中心偏距 {d['cup_pos']:g} mm，臂宽 {d['arm_w']:g} mm。")
    else:
        print(f"吸盘 {d['cup']:g} mm，支架 {d['bracket']:g} mm，真空腔 {d['chamber']:g} mm。")
    print(f"TCP (0, 0, +{d['tcp_z']:g}) mm，四元数 (1, 0, 0, 0)。")
    print(f"SAT 22.0，1 个实体，包围盒 (mm) {result['box_mm']}")
    print(f"SAT 文件 {result['sat']}\n零件文件 {result['sldprt']}")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    pythoncom.CoInitialize()
    try:
        main()
    except (RuntimeError, OSError, pywintypes.com_error) as exc:
        print(f"生成失败：{exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        pythoncom.CoUninitialize()
