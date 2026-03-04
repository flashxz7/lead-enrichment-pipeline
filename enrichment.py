import os
import json
import requests
from openai import OpenAI
from concurrent.futures import ThreadPoolExecutor, as_completed

client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

FIRECRAWL_KEY = os.environ.get("FIRECRAWL_API_KEY", "")
SERP_KEY = os.environ.get("SERPAPI_KEY", "")
GNEWS_KEY = os.environ.get("GNEWS_API_KEY", "")


def scrape_site(url):
    if not url or not FIRECRAWL_KEY:
        return ""
    if not url.startswith("http"):
        url = f"https://{url}"
    try:
        resp = requests.post(
            "https://api.firecrawl.dev/v1/scrape",
            headers={"Authorization": f"Bearer {FIRECRAWL_KEY}"},
            json={"url": url, "formats": ["markdown"]},
            timeout=30
        )
        data = resp.json()
        if data.get("success"):
            return (data.get("data", {}).get("markdown", "") or "")[:5000]
    except Exception:
        pass
    return ""


def search_company(name):
    if not name or not SERP_KEY:
        return ""
    try:
        resp = requests.get("https://serpapi.com/search", params={
            "q": name,
            "api_key": SERP_KEY,
            "num": 5,
            "gl": "us",
            "hl": "en"
        }, timeout=15)
        hits = resp.json().get("organic_results", [])
        bits = [f"{h.get('title', '')}: {h.get('snippet', '')}" for h in hits[:5]]
        return "\n".join(bits)
    except Exception:
        return ""


def pull_news(name):
    if not name or not GNEWS_KEY:
        return ""
    try:
        resp = requests.get("https://gnews.io/api/v4/search", params={
            "q": name,
            "token": GNEWS_KEY,
            "max": 5,
            "lang": "en"
        }, timeout=15)
        articles = resp.json().get("articles", [])
        lines = [f"{a.get('title', '')} — {a.get('description', '')}" for a in articles[:5]]
        return "\n".join(lines)
    except Exception:
        return ""


def extract_profile(name, site_text, search_text, news_text):
    blob = f"""Company: {name}

--- website content ---
{site_text[:3000] if site_text else 'unavailable'}

--- search results ---
{search_text[:2000] if search_text else 'unavailable'}

--- recent news ---
{news_text[:1500] if news_text else 'none found'}"""

    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            response_format={"type": "json_object"},
            temperature=0.2,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a business research analyst. Given raw data about a company, "
                        "extract a structured profile. Return JSON with these exact keys: "
                        "industry, sub_industry, primary_product, target_customer, "
                        "estimated_size (one of: Startup, SMB, Mid-Market, Enterprise, Unknown), "
                        "key_offering (concise paragraph about their core value proposition), "
                        "news_summary (brief digest of recent news, or 'No recent news available')."
                    )
                },
                {"role": "user", "content": blob}
            ]
        )
        return json.loads(resp.choices[0].message.content)
    except Exception:
        return {}


def generate_angles(name, profile):
    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            response_format={"type": "json_object"},
            temperature=0.3,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a sales strategist at an AI-powered logistics "
                        "automation company. Given a prospect company profile, generate specific "
                        "sales intelligence. Return JSON with exactly these keys: "
                        "sales_angle_1, sales_angle_2, sales_angle_3 "
                        "(each a concrete, tailored approach for selling logistics/supply-chain "
                        "automation to this specific company), "
                        "risk_signal_1, risk_signal_2, risk_signal_3 "
                        "(each a specific red flag or concern when pursuing this prospect). "
                        "Be specific to the company, not generic."
                    )
                },
                {
                    "role": "user",
                    "content": f"Company: {name}\n\nProfile:\n{json.dumps(profile, indent=2)}"
                }
            ]
        )
        return json.loads(resp.choices[0].message.content)
    except Exception:
        return {}


def enrich_row(row):
    name = row.get("Company Name", "").strip()
    website = row.get("Website", "").strip()

    site_text = scrape_site(website)
    search_text = search_company(name)
    news_text = pull_news(name)

    sources = []
    if site_text:
        sources.append("Company Website (Firecrawl)")
    if search_text:
        sources.append("Google Search (SerpAPI)")
    if news_text:
        sources.append("News (GNews)")
    sources.append("GPT-4o-mini")

    profile = extract_profile(name, site_text, search_text, news_text)
    angles = generate_angles(name, profile)

    return {
        "Company Name": name,
        "Website": website,
        "Industry": profile.get("industry", ""),
        "Sub-Industry": profile.get("sub_industry", ""),
        "Primary Product / Service": profile.get("primary_product", ""),
        "Target Customer (ICP)": profile.get("target_customer", ""),
        "Estimated Company Size": profile.get("estimated_size", ""),
        "Recent News Summary": profile.get("news_summary", ""),
        "Key Offering Summary": profile.get("key_offering", ""),
        "Sales Angle 1": angles.get("sales_angle_1", ""),
        "Sales Angle 2": angles.get("sales_angle_2", ""),
        "Sales Angle 3": angles.get("sales_angle_3", ""),
        "Risk Signal 1": angles.get("risk_signal_1", ""),
        "Risk Signal 2": angles.get("risk_signal_2", ""),
        "Risk Signal 3": angles.get("risk_signal_3", ""),
        "Data Sources Used": ", ".join(sources)
    }


def run_pipeline(rows, progress_cb=None):
    results = [None] * len(rows)

    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {pool.submit(enrich_row, row): i for i, row in enumerate(rows)}
        for future in as_completed(jobs):
            idx = jobs[future]
            try:
                results[idx] = future.result()
            except Exception:
                results[idx] = {
                    "Company Name": rows[idx].get("Company Name", ""),
                    "Website": rows[idx].get("Website", ""),
                }
            finally:
                if progress_cb:
                    progress_cb()

    return [r for r in results if r]
