import asyncio
import os
import aiohttp
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn
from typing import List, Optional
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

app = FastAPI(title="Onyx Omnibus API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class JobListing(BaseModel):
    title: str
    company: str
    location: str
    salary: str = "Not Specified"
    skills: List[str] = []
    experience: str = "Not Specified"
    description: str = ""
    date_posted: str = ""
    job_type: str = "Full-time"
    apply_link: str
    source: str = "LinkedIn" # Identify frontend portal

async def scrape_linkedin_jobs(role: str, location: str, work_type: str, pages: int = 1) -> List[JobListing]:
    jobs: List[JobListing] = []
    wt_map = {"Remote": "2", "On-site": "1", "Hybrid": "3"}
    wt_param = f"&f_WT={wt_map[work_type]}" if work_type in wt_map else ""
    base_url = f"https://www.linkedin.com/jobs/search/?keywords={role}&location={location}{wt_param}&f_TPR=r604800&sortBy=DD"

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36")
        page = await context.new_page()
        try:
            await page.goto(base_url, timeout=60000)
            await page.wait_for_selector(".jobs-search__results-list", timeout=15000)
            for _ in range(pages):
                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await page.wait_for_timeout(1000)
                
            content = await page.content()
            soup = BeautifulSoup(content, "html.parser")
            for card in soup.select(".jobs-search__results-list li"):
                title_elem = card.select_one(".base-search-card__title")
                company_elem = card.select_one(".base-search-card__subtitle")
                location_elem = card.select_one(".job-search-card__location")
                link_elem = card.select_one(".base-card__full-link")
                date_elem = card.select_one("time")
                if not title_elem or not link_elem: continue
                
                title = title_elem.get_text(strip=True)
                apply_link = link_elem.get("href", "").split("?")[0]
                jobs.append(JobListing(
                    title=title,
                    company=company_elem.get_text(strip=True) if company_elem else "Employer",
                    location=location_elem.get_text(strip=True) if location_elem else location,
                    apply_link=apply_link,
                    date_posted=date_elem.get("datetime", "") if date_elem else "Recent",
                    description=f"LinkedIn Listing: {title}. View full details on platform.",
                    source="LinkedIn"
                ))
        except Exception:
            pass
        finally:
            await browser.close()
    return jobs

async def fetch_remotive_jobs(role: str, limit: int = 15) -> List[JobListing]:
    """Fetches remote jobs from startup/tech API aggregator covering multiple company boards."""
    jobs: List[JobListing] = []
    url = f"https://remotive.com/api/remote-jobs?search={role}&limit={limit}"
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=10) as response:
                if response.status == 200:
                    data = await response.json()
                    for item in data.get("jobs", [])[:limit]:
                        # Format the HTML description properly
                        desc_text = BeautifulSoup(item.get("description", "")[:500], "html.parser").get_text(strip=True)
                        jobs.append(JobListing(
                            title=item.get("title", ""),
                            company=item.get("company_name", ""),
                            location=item.get("candidate_required_location", "Remote"),
                            salary=item.get("salary", "") or "Market Rate",
                            job_type=item.get("job_type", "Full-time").replace("_", " ").title(),
                            date_posted=item.get("publication_date", "Recent")[:10],
                            description=desc_text + "...",
                            apply_link=item.get("url", ""),
                            source="Global Aggregator"
                        ))
    except Exception as e:
        print(f"Remotive API error: {e}")
    return jobs

@app.get("/api/jobs", response_model=List[JobListing])
async def get_jobs(
    role: str = Query(..., description="Job role to search"),
    location: str = Query("Worldwide", description="Location to search"),
    work_type: str = Query("Remote", description="Work type: Remote, On-site, Hybrid, Any")
):
    # Run multiple scrapers/extractors concurrently
    tasks = [scrape_linkedin_jobs(role, location, work_type, pages=1)]
    
    # Remotive specializes in global remote jobs
    if work_type in ["Remote", "Any"]:
        tasks.append(fetch_remotive_jobs(role, limit=15))
        
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    all_jobs = []
    for res in results:
        if isinstance(res, list):
            all_jobs.extend(res)
            
    # Deduplicate
    unique_jobs = {}
    for job in all_jobs:
        key = f"{job.title}-{job.company}".lower()
        if key not in unique_jobs:
            unique_jobs[key] = job
            
    return list(unique_jobs.values())

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000)) if os.environ.get("PORT") else 8000
    uvicorn.run(app, host="0.0.0.0", port=port)
