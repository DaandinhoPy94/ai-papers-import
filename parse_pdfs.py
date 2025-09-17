import os
import re
import time
import requests
from dotenv import load_dotenv
from lxml import etree
from supabase import create_client, Client
from datetime import date, datetime
from dateutil import parser as dateparser

# --------------------------
# 1. Supabase setup
# --------------------------
load_dotenv()
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# Grobid API endpoint
GROBID_URL = "http://localhost:8070/api/processFulltextDocument"

# Log file
LOG_FILE = "import.log"

# --------------------------
# 2. Helpers
# --------------------------
def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")

def normalize_date(raw_date: str) -> str:
    try:
        parsed = dateparser.parse(raw_date, fuzzy=True).date()
        return parsed.isoformat()
    except Exception:
        return str(date.today())

def with_retry(func, *args, retries=3, delay=2, **kwargs):
    for attempt in range(retries):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(delay)
            else:
                raise

def log_result(status, file, message):
    with open(LOG_FILE, "a") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M} | {status:<7} | {file} | {message}\n")

# --------------------------
# 3. Icon mapping
# --------------------------
ICON_MAP = {
    "language": "3414fe23-4da6-4638-94e0-0d8d0f3c0507", # language_icon
    "vision": "481f56aa-777e-4dd6-ae5e-8df0d1171198",   # vision_icon
    "scaling": "99f6e8ef-1905-4015-bd7e-e41cd99e7905", # scaling_icon
    "agents": "c583d0aa-c952-4af9-80fe-22474372167b",  # agents_icon
    "open source": "140d99bd-2251-4af2-beae-c40ad3dd720f", # open_source_icon
    "ethics": "d9d0513c-ee24-4881-86eb-d351a169c67f"   # ethics_icon
}

def get_icon_for_title(title: str):
    lower_title = title.lower()
    for keyword, icon_id in ICON_MAP.items():
        if keyword in lower_title:
            return icon_id
    return None

# --------------------------
# 4. Parse & Insert
# --------------------------
def parse_and_insert(pdf_file: str):
    print(f"\n📂 Processing {pdf_file}")
    try:
        # Stuur PDF naar Grobid
        with open(pdf_file, "rb") as f:
            files = {"input": f}
            resp = with_retry(requests.post, GROBID_URL, files=files, timeout=60)
        if resp.status_code != 200:
            raise Exception(f"Grobid failed (status {resp.status_code})")

        xml_content = resp.text
        parser = etree.XMLParser(ns_clean=True)
        root = etree.fromstring(xml_content.encode("utf-8"), parser)
        ns = {"tei": "http://www.tei-c.org/ns/1.0"}

        # Metadata
        title = root.xpath("//tei:titleStmt/tei:title/text()", namespaces=ns)
        authors = root.xpath("//tei:titleStmt/tei:author/tei:persName//text()", namespaces=ns)
        abstract_paras = root.xpath("//tei:profileDesc/tei:abstract//tei:p//text()", namespaces=ns)
        pub_date_raw = root.xpath("//tei:sourceDesc//tei:date/text()", namespaces=ns)

        title = title[0] if title else os.path.basename(pdf_file).replace(".pdf", "")
        authors = [a.strip() for a in authors if a.strip()]
        abstract = " ".join(abstract_paras)
        pub_date = normalize_date(pub_date_raw[0]) if pub_date_raw else str(date.today())

        slug = slugify(title)
        cover_icon_id = get_icon_for_title(title)

        paper_data = {
            "title": title,
            "slug": slug,
            "authors": authors,
            "publication_date": pub_date,
            "summary": abstract,
            "seo_title": title[:60],
            "seo_description": abstract[:160],
            "cover_icon_id": cover_icon_id
        }

        # Upsert paper
        resp = supabase.table("ai_papers").upsert(paper_data, on_conflict="slug").execute()
        paper_id = resp.data[0]["id"]
        print(f"✅ Upserted paper '{title}' (slug={slug}) with id {paper_id}")

        # Oude secties/figuren verwijderen
        supabase.table("ai_paper_sections").delete().eq("paper_id", paper_id).execute()
        supabase.table("ai_paper_figures").delete().eq("paper_id", paper_id).execute()

        # Secties
        sections = root.xpath("//tei:text//tei:div", namespaces=ns)
        for i, sec in enumerate(sections, start=1):
            sec_title = sec.xpath("./tei:head/text()", namespaces=ns)
            sec_texts = sec.xpath(".//tei:p//text()", namespaces=ns)
            supabase.table("ai_paper_sections").insert({
                "paper_id": paper_id,
                "section_title": sec_title[0] if sec_title else f"Sectie {i}",
                "section_order": i,
                "content": " ".join([t.strip() for t in sec_texts if t.strip()])
            }).execute()

        # Figuren
        figures = root.xpath("//tei:figure", namespaces=ns)
        for i, fig in enumerate(figures, start=1):
            fig_title = fig.xpath("./tei:head/text()", namespaces=ns)
            fig_caption = fig.xpath("./tei:figDesc/text()", namespaces=ns)
            supabase.table("ai_paper_figures").insert({
                "paper_id": paper_id,
                "type": "figure",
                "title": fig_title[0] if fig_title else f"Figure {i}",
                "caption": fig_caption[0] if fig_caption else None,
                "alt": f"Figure {i} from {title}"
            }).execute()

        # Tabellen
        tables = root.xpath("//tei:table", namespaces=ns)
        for i, tab in enumerate(tables, start=1):
            table_html = etree.tostring(tab, encoding="unicode", method="xml")
            supabase.table("ai_paper_figures").insert({
                "paper_id": paper_id,
                "type": "table",
                "title": f"Tabel {i}",
                "content": table_html,
                "alt": f"Tabel {i} uit {title}"
            }).execute()

        print(f"📑 {len(sections)} sections | 🖼️ {len(figures)} figures | 📊 {len(tables)} tables")
        log_result("SUCCESS", os.path.basename(pdf_file), f"sections={len(sections)}, figures={len(figures)}, tables={len(tables)}")

    except Exception as e:
        print(f"❌ Error processing {pdf_file}: {e}")
        log_result("ERROR", os.path.basename(pdf_file), f"reason={e}")

# --------------------------
# 5. Batch loop
# --------------------------
def main():
    folder = "/Users/daan/Library/CloudStorage/GoogleDrive-tech@paiconnect.nl/Mijn Drive/AI dagelijks/Papers"
    for file in os.listdir(folder):
        if file.endswith(".pdf"):
            parse_and_insert(os.path.join(folder, file))

if __name__ == "__main__":
    main()
