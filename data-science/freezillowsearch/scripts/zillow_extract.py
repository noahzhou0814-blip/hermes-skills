#!/usr/bin/env python3
"""
Free Zillow property data extractor via CDP.
Usage: python3 zillow_extract.py <zpid>          # eg: 48749425
       python3 zillow_extract.py <url>           # full Zillow URL
"""
import subprocess, json, websocket, re, time, sys

def get_zillow_property(url_or_zpid):
    result = subprocess.run(['curl', '-s', 'http://localhost:9222/json'],
                          capture_output=True, text=True)
    tabs = json.loads(result.stdout)
    
    target = None
    for t in tabs:
        if 'zillow.com' in t.get('url','') and t.get('type')=='page':
            target = t
            break
    if not target:
        target = [t for t in tabs if t.get('type')=='page'][0]
        if not target:
            raise RuntimeError("No browser tabs available")
    
    ws = websocket.create_connection(target['webSocketDebuggerUrl'])
    
    url = url_or_zpid if url_or_zpid.startswith('http') else \
          f"https://www.zillow.com/homedetails/{url_or_zpid}_zpid/"
    
    ws.send(json.dumps({"id":1, "method":"Page.navigate", "params":{"url":url}}))
    time.sleep(0.5); ws.recv()
    time.sleep(5)
    
    ws.send(json.dumps({"id":2, "method":"Runtime.evaluate",
        "params":{"expression":"document.documentElement.outerHTML",
                  "returnByValue":True}}))
    time.sleep(3)
    html = json.loads(ws.recv())['result']['result']['value']
    ws.close()
    
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html)
    if not match:
        raise RuntimeError("No __NEXT_DATA__ found — session may need CAPTCHA")
    
    nd = json.loads(match.group(1))
    cache_str = nd['props']['pageProps']['componentProps']['gdpClientCache']
    cache = json.loads(cache_str)
    query_key = list(cache.keys())[0]
    prop = cache[query_key]['property']
    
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
    }

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python3 zillow_extract.py <zpid or url>")
        sys.exit(1)
    
    try:
        data = get_zillow_property(sys.argv[1])
        print(json.dumps(data, indent=2))
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
