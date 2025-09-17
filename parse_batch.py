import os
import re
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
# 2. Helpers
# --------------------------
def slugify(name: str) -> str:
    """Maak een nette slug uit de bestandsnaam"""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")

def parse_and_insert(xml_file: str):
    print(f"\n📂 Processing {xml_file}")

    # XML parsen
    parser = etree.XMLParser(ns_clean=True)
    tree = etree.parse(xml_file, parser)
    root = tree.getroot()
    ns = {"tei": "http://www.tei-c.org/ns/1.0"}

    # Metadata
    title = root.xpath("//tei:titleStmt/tei:title/text()", namespaces=ns)
    authors = root.xpath("//tei:titleStmt/tei:author/tei:persName//text()", namespaces=ns)
    abstract_paras = root.xpath("//tei:profileDesc/tei:abstract//tei:p//text()", namespaces=ns)

    title = title[0] if title else os.path.basename(xml_file).replace(".xml", "")
    authors = [a.strip() for a in authors if a.strip()]
    abstract = " ".join(abstract_paras)

    slug = slugify(title)

    paper_data = {
        "title": title,
        "slug": slug,
        "authors": authors,
        "summary": abstract,
        "seo_title": title[:60],
        "seo_description": abstract[:160]
    }

    # Upsert paper
    resp = supabase.table("ai_papers").upsert(paper_data, on_conflict="slug").execute()
    paper_id = resp.data[0]["id"]
    print(f"✅ Upserted paper '{title}' (slug={slug}) with id {paper_id}")

    # Oude secties & figuren verwijderen
    supabase.table("ai_paper_sections").delete().eq("paper_id", paper_id).execute()
    supabase.table("ai_paper_figures").delete().eq("paper_id", paper_id).execute()

    # Secties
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

    # Figuren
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

    # Tabellen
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

# --------------------------
# 3. Batch run
# --------------------------
def main():
    folder = "."  # huidige map
    for file in os.listdir(folder):
        if file.endswith(".xml"):
            parse_and_insert(os.path.join(folder, file))

if __name__ == "__main__":
    main()
