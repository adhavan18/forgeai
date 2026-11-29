"""builds the demo document folders from data/sources.

- markdown sources -> PDF (reportlab), so the factory is exercised on real pdf extraction, not just text
- the spares catalogue csv is synthesized here, deterministically (seeded), so it's reproducible
the prose documents were synthesized with an llm using the prompts in data/SYNTHESIS.md and then edited.
"""
from __future__ import annotations

import csv
import random
import re
import sys
from pathlib import Path

from reportlab import rl_config
from reportlab.lib.pagesizes import A4

rl_config.invariant = 1   # byte-identical pdfs on every build, so the doc hashes in run manifests stay valid
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "sources"
DEMOS = ROOT / "data" / "demos"


def md_to_pdf(src: Path, dst: Path) -> None:
    ss = getSampleStyleSheet()
    story = []
    for block in re.split(r"\n\s*\n", src.read_text(encoding="utf-8").strip()):
        b = block.strip()
        if b.startswith("# "):
            story.append(Paragraph(b[2:], ss["Title"]))
        elif re.match(r"^\d+(\.\d+)*\.?\s+\S", b) and len(b) < 80 and "\n" not in b:
            story.append(Paragraph(b, ss["Heading2"]))
        else:
            story.append(Paragraph(b.replace("\n", " "), ss["BodyText"]))
        story.append(Spacer(1, 4))
    dst.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(dst), pagesize=A4, title=src.stem).build(story)


PARTS = [
    # (description, equipment, maker, critical, price range, lead range, moq, supplier, hazmat)
    ("Fuel injection valve nozzle", "Main engine", "Malabar Diesel", "Y", (380, 520), (21, 35), 2, "Kochi Marine Spares", "N"),
    ("Exhaust valve spindle", "Main engine", "Malabar Diesel", "Y", (2800, 3600), (35, 60), 1, "Kochi Marine Spares", "N"),
    ("Cylinder liner O-ring set", "Main engine", "Malabar Diesel", "Y", (140, 220), (14, 21), 4, "Kochi Marine Spares", "N"),
    ("Piston ring set", "Main engine", "Malabar Diesel", "Y", (1900, 2500), (30, 45), 1, "Kochi Marine Spares", "N"),
    ("Turbocharger bearing kit", "Main engine", "Konkan Turbo", "Y", (4200, 5600), (40, 70), 1, "Kochi Marine Spares", "N"),
    ("Fuel pump plunger and barrel", "Auxiliary engine", "Nilgiri Engines", "Y", (650, 900), (21, 30), 1, "Kochi Marine Spares", "N"),
    ("Connecting rod bearing shell", "Auxiliary engine", "Nilgiri Engines", "Y", (310, 450), (14, 28), 2, "Kochi Marine Spares", "N"),
    ("Cylinder head gasket", "Auxiliary engine", "Nilgiri Engines", "Y", (85, 130), (7, 14), 4, "Kochi Marine Spares", "N"),
    ("Lube oil filter element", "Auxiliary engine", "Nilgiri Engines", "Y", (28, 45), (5, 10), 10, "Kochi Marine Spares", "N"),
    ("Purifier bowl seal kit", "Fuel oil purifier", "Coromandel Separators", "N", (240, 360), (10, 21), 2, "Kochi Marine Spares", "N"),
    ("Purifier vertical shaft bearing", "Fuel oil purifier", "Coromandel Separators", "N", (520, 700), (21, 35), 1, "Kochi Marine Spares", "N"),
    ("Fire pump mechanical seal", "Fire pump", "Sahyadri Pumps", "Y", (410, 560), (14, 21), 1, "Kochi Marine Spares", "N"),
    ("Fire pump impeller", "Fire pump", "Sahyadri Pumps", "Y", (890, 1200), (28, 42), 1, "Kochi Marine Spares", "N"),
    ("Ballast pump wear ring", "Ballast pump", "Sahyadri Pumps", "N", (160, 240), (14, 21), 2, "Kochi Marine Spares", "N"),
    ("Steering gear hydraulic pump seal kit", "Steering gear", "Arabian Hydraulics", "Y", (330, 470), (21, 30), 1, "Kochi Marine Spares", "N"),
    ("Steering gear solenoid valve", "Steering gear", "Arabian Hydraulics", "Y", (1150, 1500), (30, 45), 1, "Kochi Marine Spares", "N"),
    ("Emergency generator starter motor", "Emergency generator", "Nilgiri Engines", "Y", (1350, 1800), (21, 35), 1, "Kochi Marine Spares", "N"),
    ("Air compressor valve plate", "Main air compressor", "Ganga Compressors", "N", (210, 300), (14, 21), 2, "Kochi Marine Spares", "N"),
    ("Air compressor piston ring set", "Main air compressor", "Ganga Compressors", "N", (180, 260), (14, 21), 2, "Kochi Marine Spares", "N"),
    ("Boiler burner nozzle", "Auxiliary boiler", "Deccan Thermal", "N", (95, 150), (10, 14), 2, "Kochi Marine Spares", "N"),
    ("Boiler water level gauge glass", "Auxiliary boiler", "Deccan Thermal", "N", (60, 95), (7, 14), 4, "Kochi Marine Spares", "N"),
    ("Circuit breaker 400A", "Main switchboard", "Vindhya Electric", "N", (780, 1050), (21, 35), 1, "Kochi Marine Spares", "N"),
    ("Insulation resistance tester", "Electrical workshop", "Vindhya Electric", "N", (420, 580), (10, 14), 1, "Kochi Marine Spares", "N"),
    ("Lead acid battery 12V 200Ah", "Emergency power", "Vindhya Electric", "Y", (310, 420), (14, 21), 2, "Kochi Marine Spares", "Y"),
    ("Refrigerant gas R404A 10kg cylinder", "Provision refrigeration", "Himalaya Cooling", "N", (260, 380), (14, 28), 1, "Kochi Marine Spares", "Y"),
    ("Refrigeration compressor valve kit", "Provision refrigeration", "Himalaya Cooling", "N", (340, 480), (21, 30), 1, "Kochi Marine Spares", "N"),
    ("Mooring rope 64mm x 220m", "Mooring", "Thar Ropes", "N", (2900, 3800), (21, 35), 1, "Gulf Ship Supply", "N"),
    ("Mooring winch brake lining", "Mooring winch", "Arabian Hydraulics", "N", (450, 620), (14, 28), 2, "Gulf Ship Supply", "N"),
    ("Windlass gear oil seal", "Windlass", "Arabian Hydraulics", "N", (120, 180), (14, 21), 2, "Gulf Ship Supply", "N"),
    ("Lifeboat davit wire rope", "Lifeboat davit", "Thar Ropes", "Y", (690, 900), (21, 30), 1, "Gulf Ship Supply", "N"),
    ("Lifeboat hook release cable", "Lifeboat davit", "Oman Safety Systems", "Y", (540, 720), (21, 35), 1, "Gulf Ship Supply", "N"),
    ("Immersion suit", "Lifesaving appliances", "Oman Safety Systems", "N", (280, 360), (7, 14), 4, "Gulf Ship Supply", "N"),
    ("Lifejacket SOLAS approved", "Lifesaving appliances", "Oman Safety Systems", "N", (55, 80), (5, 10), 10, "Gulf Ship Supply", "N"),
    ("SCBA breathing apparatus set", "Fire fighting equipment", "Oman Safety Systems", "N", (1450, 1900), (14, 21), 1, "Gulf Ship Supply", "N"),
    ("CO2 extinguisher 5kg", "Fire fighting equipment", "Oman Safety Systems", "N", (120, 170), (7, 14), 4, "Gulf Ship Supply", "Y"),
    ("Fire hose 15m with couplings", "Fire fighting equipment", "Oman Safety Systems", "N", (90, 140), (7, 14), 4, "Gulf Ship Supply", "N"),
    ("Gas detector 4-gas portable", "Enclosed space entry", "Oman Safety Systems", "N", (780, 980), (10, 14), 1, "Gulf Ship Supply", "N"),
    ("Gas detector calibration gas", "Enclosed space entry", "Oman Safety Systems", "N", (160, 220), (10, 21), 2, "Gulf Ship Supply", "Y"),
    ("Anti-fouling paint 20L", "Hull maintenance", "Sindh Coatings", "N", (240, 320), (10, 14), 5, "Gulf Ship Supply", "Y"),
    ("Deck paint grey 20L", "Deck maintenance", "Sindh Coatings", "N", (130, 190), (7, 14), 5, "Gulf Ship Supply", "Y"),
    ("Paint thinner 20L", "Deck maintenance", "Sindh Coatings", "N", (70, 110), (7, 14), 5, "Gulf Ship Supply", "Y"),
    ("Hatch cover rubber packing 10m", "Cargo hatch covers", "Thar Ropes", "N", (210, 290), (14, 21), 3, "Gulf Ship Supply", "N"),
    ("Pilot ladder 9m", "Deck equipment", "Thar Ropes", "N", (640, 850), (14, 21), 1, "Gulf Ship Supply", "N"),
    ("Bilge water separator filter", "Oily water separator", "Coromandel Separators", "N", (380, 520), (14, 28), 2, "Kochi Marine Spares", "N"),
    ("Sewage plant blower diaphragm", "Sewage treatment plant", "Ganga Compressors", "N", (150, 230), (14, 21), 2, "Kochi Marine Spares", "N"),
]


def build_catalogue(dst: Path, seed: int = 2026) -> None:
    rng = random.Random(seed)
    rows = []
    prefixes = {"Kochi Marine Spares": "KMS", "Gulf Ship Supply": "GSS"}
    for i, (desc, eq, maker, crit, pr, lr, moq, sup, haz) in enumerate(PARTS):
        rows.append({
            "part_no": f"{prefixes[sup]}-{1000 + i * 7 + rng.randint(0, 6)}",
            "description": desc, "equipment": eq, "maker": maker, "critical": crit,
            "unit_price_usd": f"{rng.uniform(*pr):.2f}", "lead_time_days": rng.randint(*lr),
            "min_order_qty": moq, "supplier": sup, "hazmat": haz,
        })
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    sms = DEMOS / "sms_assistant" / "docs"
    for p in sorted((SRC / "sms").glob("*.md")):
        md_to_pdf(p, sms / f"{p.stem}.pdf")
    proc = DEMOS / "procurement_assistant" / "docs"
    md_to_pdf(SRC / "procurement" / "procurement_policy.md", proc / "procurement_policy.pdf")
    md_to_pdf(SRC / "procurement" / "supplier_terms_kochi_marine.md", proc / "supplier_terms_kochi_marine.pdf")
    # keep one doc as markdown on purpose: mixed formats in one folder
    (proc / "supplier_terms_gulf_ship_supply.md").write_text(
        (SRC / "procurement" / "supplier_terms_gulf_ship_supply.md").read_text(encoding="utf-8"), encoding="utf-8")
    build_catalogue(proc / "spares_catalogue.csv")

    # regression scenario: the sms documents get revised. three deliberate changes:
    #  - hours of rest: minimum rest raised from 10 to 11 hours in 24h (rev 4)
    #  - permit to work: permit validity cut from 8 hours to 6 hours (rev 7)
    #  - incident reporting procedure withdrawn from the folder (pending rewrite)
    v2 = DEMOS / "sms_assistant" / "docs_v2"
    edits = {
        "hours_of_rest": [("minimum of 10 hours of rest", "minimum of 11 hours of rest"), ("Revision 3", "Revision 4")],
        "permit_to_work": [("maximum of 8 hours", "maximum of 6 hours"), ("Revision 6", "Revision 7")],
    }
    for p in sorted((SRC / "sms").glob("*.md")):
        if p.stem == "incident_reporting":
            continue
        text = p.read_text(encoding="utf-8")
        for a, b in edits.get(p.stem, []):
            assert a in text, (p.stem, a)
            text = text.replace(a, b)
        tmp = v2 / f"{p.stem}.md.tmp"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(text, encoding="utf-8")
        md_to_pdf(tmp, v2 / f"{p.stem}.pdf")
        tmp.unlink()
    for extra in sys.argv[1:]:
        print("unknown arg", extra)
    print("demo data built")


if __name__ == "__main__":
    main()
