def run(input):
    query = input.get("query") or input.get("goal") or "product discovery"
    hits = web.search(
        query=query,
        include_domains=input.get("include_domains") or input.get("includeDomains"),
        exclude_domains=input.get("exclude_domains") or input.get("excludeDomains"),
        start_date=input.get("start_date") or input.get("startDate"),
        end_date=input.get("end_date") or input.get("endDate"),
        max_results=input.get("max_results") or input.get("maxResults") or 8,
    )
    sources = []
    for hit in hits:
        url = hit.url
        if not url:
            continue
        page = web.fetch(url=url)
        sources.append(
            {
                "title": page.title,
                "url": page.url,
                "excerpt": page.excerpt,
                "kind": "web",
            }
        )
    return {"sources": sources}
