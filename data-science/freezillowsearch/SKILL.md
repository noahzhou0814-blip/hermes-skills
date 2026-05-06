---
name: freezillowsearch
description: Free Zillow property data extraction via CDP — navigate to property page, extract __NEXT_DATA__ JSON for all fields (zestimate, beds, baths, sqft, etc.). No API key needed.
category: data-science
---

# Free Zillow Property Search (CDP)

Extract full Zillow property data (zestimate, price, beds, baths, sqft, lot size, year built, tax assessed, last sold, photos, etc.) without any API key. Uses the user's Chrome CDP session on port 9222.

## Prerequisites

- Chrome running with remote debugging on port 9222 (user's `--user-data-dir=/tmp/zillow_cdp`)
- The CDP Chrome must have a valid Zillow session (already solved PerimeterX CAPTCHA)
- Python with `websocket-client` (`pip3 install websocket-client`)
- If the CDP session expires, manually solve one CAPTCHA on zillow.com to re-establish

## Quick Start — Single Property Lookup

```python
import subprocess, json, websocket, re, time

def get_zillow_property(url_or_zpid):
    """Extract all Zillow property data from CDP Chrome."""
    # Find Zillow tab or use existing
    result = subprocess.run(['curl', '-s', 'http://localhost:9222/json'],
                          capture_output=True, text=True)
    tabs = json.loads(result.stdout)
    
    # Use existing Zillow tab or any page tab
    target = None
    for t in tabs:
        if 'zillow.com' in t.get('url','') and t.get('type')=='page':
            target = t
            break
    if not target:
        target = [t for t in tabs if t.get('type')=='page'][0]
    
    ws = websocket.create_connection(target['webSocketDebuggerUrl'])
    
    # Navigate to property page
    url = url_or_zpid if url_or_zpid.startswith('http') else \
          f"https://www.zillow.com/homedetails/{url_or_zpid}_zpid/"
    ws.send(json.dumps({"id":1, "method":"Page.navigate", "params":{"url":url}}))
    time.sleep(0.5); ws.recv()
    time.sleep(5)  # Wait for page load
    
    # Extract full HTML and parse __NEXT_DATA__
    ws.send(json.dumps({"id":2, "method":"Runtime.evaluate",
        "params":{"expression":"document.documentElement.outerHTML",
                  "returnByValue":True}}))
    time.sleep(3)
    html = json.loads(ws.recv())['result']['result']['value']
    
    ws.close()
    
    # Parse the cached GraphQL response
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html)
    if not match:
        return {"error": "No __NEXT_DATA__ found — page may be blocked"}
    
    nd = json.loads(match.group(1))
    cache_str = nd['props']['pageProps']['componentProps']['gdpClientCache']
    cache = json.loads(cache_str)
    query_key = list(cache.keys())[0]
    prop = cache[query_key]['property']
    
    # Extract key fields
    address = prop.get('address', {})
    return {
        'zpid': prop.get('zpid'),
        'streetAddress': address.get('streetAddress', prop.get('streetAddress')),
        'city': address.get('city', prop.get('city')),
        'state': address.get('state', prop.get('state')),
        'zipcode': address.get('zipcode', prop.get('zipcode')),
        'homeStatus': prop.get('homeStatus'),
        'homeType': prop.get('homeType'),
        'bedrooms': prop.get('bedrooms'),
        'bathrooms': prop.get('bathrooms'),
        'livingArea': prop.get('livingArea'),
        'lotSize': prop.get('lotSize'),
        'yearBuilt': prop.get('yearBuilt'),
        'zestimate': prop.get('zestimate'),
        'rentZestimate': prop.get('rentZestimate'),
        'price': prop.get('price'),
        'taxAssessedValue': prop.get('taxAssessedValue'),
        'lastSoldPrice': prop.get('lastSoldPrice'),
        'dateSold': prop.get('dateSold'),
        'latitude': prop.get('latitude'),
        'longitude': prop.get('longitude'),
        '_raw': prop  # All 117 fields
    }
```

## Batch/Spreadsheet Workflow

For multiple addresses from a spreadsheet:

1. Load addresses from the spreadsheet (CSV, Numbers, etc.)
2. For each address, first search Zillow to find the zpid:
   - Navigate to `https://www.zillow.com/homes/{address}_rb/`
   - Extract the zpid from the search results or redirect URL
3. Then call `get_zillow_property(zpid)` for full details
4. Write results back to the spreadsheet

## Operation Names (for GraphQL)

The `__NEXT_DATA__` gdpClientCache uses different operation names depending on property type:
- `NotForSalePriorityQuery` — off-market / not-for-sale properties
- `ForSalePriorityQuery` — currently listed properties
- Other queries for rental, sold, etc.

Always parse by iterating `cache.keys()` rather than hardcoding the operation name.

### Pitfalls (updated)

- **Session expiry**: CDP Chrome session may expire after days
- **Page redirects**: Zillow may redirect through ad trackers. Wait 5+ seconds before extracting HTML
- **__NEXT_DATA__ removal**: React hydration removes this element. Extract HTML immediately after page load
- **Rate limiting**: Add 3-5 second delays between lookups
- **URL format**: Use `homedetails/{address}/{zpid}_zpid/` for direct access
- **Python urllib vs CDP**: Python's urllib returns 502 on some CDP endpoints. Use curl via subprocess or websocket-client
- **Proxy interference**: The async websockets library detects system proxy settings. Use websocket-client (sync) instead
- **Search pages ≠ property pages**: Zillow search results pages (`/homes/..._rb/`) do NOT contain `__NEXT_DATA__` with property details. You must navigate to the specific property detail page (`/homedetails/..._zpid/`). If you only have an address, search Zillow first to find the zpid, then navigate to the detail page

## Photo Download

After extracting property data, download all listing photos at max resolution (1536px):

```python
import urllib.request, os

def download_property_photos(prop, output_dir=None):
    """Extract and download all listing photos from __NEXT_DATA__."""
    if not output_dir:
        addr = prop.get('address', {})
        slug = f"{addr.get('streetAddress','').replace(' ','_')}_{addr.get('city','')}"
        output_dir = os.path.expanduser(f"~/Downloads/{slug}")
    os.makedirs(output_dir, exist_ok=True)

    photos = []
    seen = set()

    # Try multiple photo sources
    for source in ['photos', 'highResPhotos']:
        if prop.get(source):
            for p in prop[source]:
                url = p.get('url')
                if not url:
                    jpeg_src = p.get('mixedSources', {}).get('jpeg', [])
                    if jpeg_src:
                        largest = max(jpeg_src, key=lambda s: s.get('width', 0))
                        url = largest.get('url')
                if url and url not in seen:
                    photos.append(url)
                    seen.add(url)

    for i, url in enumerate(photos):
        # Upgrade to 1536px (Zillow CDN max)
        hi_url = re.sub(r'w=\d+', 'w=1536', url)
        filename = f"{output_dir}/{i+1:02d}.jpg"
        urllib.request.urlretrieve(hi_url, filename)
        print(f"  [{i+1}/{len(photos)}] {os.path.basename(filename)} "
              f"— {os.path.getsize(filename)//1024}KB")

    return output_dir
```

- **Resolution cap**: Zillow CDN maxes at 1536px. `w=2048` returns the same image
- **Source priority**: `photos` > `highResPhotos` > `responsivePhotos`
- **Zero-padded naming** (`01.jpg`) preserves Zillow's listing order
- **No auth needed** for CDN downloads — photos are served from `photos.zillowstatic.com`

## Example Output

```
ZPID: 48749425
Address: 2114 Bigelow Ave N, Seattle, WA 98109
Status: OTHER (off-market)
4 bed | 3 bath | 3,470 sqft | 4,680 sqft lot
Year Built: 1924
Zestimate: $2,180,600
Rent Zestimate: $5,806
Last Sold: $995,000
```
