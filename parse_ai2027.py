import os
from dotenv import load_dotenv
from lxml import etree
from supabase import create_client, Client

# --------------------------
# 1. Supabase setup
# --------------------------
load_dotenv()
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# --------------------------
# 2. Load TEI XML
# --------------------------
tei_file = "ai2027.xml"
parser = etree.XMLParser(ns_clean=True)
tree = etree.parse(tei_file, parser)
root = tree.getroot()
ns = {"tei": "http://www.tei-c.org/ns/1.0"}

# --------------------------
# 3. Extract metadata
# --------------------------
title = root.xpath("//tei:titleStmt/tei:title/text()", namespaces=ns)
authors = root.xpath("//tei:titleStmt/tei:author/tei:persName//text()", namespaces=ns)
abstract_paras = root.xpath("//tei:profileDesc/tei:abstract//tei:p//text()", namespaces=ns)

title = title[0] if title else "Untitled"
authors = [a.strip() for a in authors if a.strip()]
abstract = " ".join(abstract_paras)

paper_data = {
    "title": title,
    "slug": "ai-2027-superintelligence",
    "authors": authors,
    "publication_date": "2025-04-03",
    "published_in": "AI Futures Project",
    "summary": abstract,
    "keywords": ["AI 2027", "superintelligence", "policy", "automation"],
    "seo_title": "AI 2027: route naar superintelligentie",
    "seo_description": "Scenario-paper over superintelligente AI in 2027 met focus op risico’s en beleid."
}

# Upsert: voorkomt duplicate key errors
resp = supabase.table("ai_papers").upsert(paper_data, on_conflict="slug").execute()
paper_id = resp.data[0]["id"]

print(f"✅ Upserted paper {title} with id {paper_id}")

# --------------------------
# 4. Cleanup oude secties & figuren (optioneel)
# --------------------------
supabase.table("ai_paper_sections").delete().eq("paper_id", paper_id).execute()
supabase.table("ai_paper_figures").delete().eq("paper_id", paper_id).execute()

print("🗑️ Oude secties en figuren verwijderd")

# --------------------------
# 5. Extract sections
# --------------------------
sections = root.xpath("//tei:text//tei:div", namespaces=ns)

for i, sec in enumerate(sections, start=1):
    sec_title = sec.xpath("./tei:head/text()", namespaces=ns)
    sec_texts = sec.xpath(".//tei:p//text()", namespaces=ns)

    section_data = {
        "paper_id": paper_id,
        "section_title": sec_title[0] if sec_title else f"Sectie {i}",
        "section_order": i,
        "content": " ".join([t.strip() for t in sec_texts if t.strip()])
    }
    supabase.table("ai_paper_sections").insert(section_data).execute()

print(f"📑 Inserted {len(sections)} sections")

# --------------------------
# 6. Extract figures
# --------------------------
figures = root.xpath("//tei:figure", namespaces=ns)

for i, fig in enumerate(figures, start=1):
    fig_title = fig.xpath("./tei:head/text()", namespaces=ns)
    fig_caption = fig.xpath("./tei:figDesc/text()", namespaces=ns)

    fig_data = {
        "paper_id": paper_id,
        "type": "figure",
        "title": fig_title[0] if fig_title else f"Figure {i}",
        "caption": fig_caption[0] if fig_caption else None,
        "alt": f"Figure {i} from {title}"
    }
    supabase.table("ai_paper_figures").insert(fig_data).execute()

print(f"🖼️ Inserted {len(figures)} figures")

# --------------------------
# 7. Extract tables
# --------------------------
tables = root.xpath("//tei:table", namespaces=ns)

for i, tab in enumerate(tables, start=1):
    table_html = etree.tostring(tab, encoding="unicode", method="xml")

    tab_data = {
        "paper_id": paper_id,
        "type": "table",
        "title": f"Tabel {i}",
        "caption": None,
        "content": table_html,
        "alt": f"Tabel {i} uit {title}"
    }
    supabase.table("ai_paper_figures").insert(tab_data).execute()

print(f"📊 Inserted {len(tables)} tables")

print("🚀 Done!")
