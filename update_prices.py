"""Fetch BrickLink sold prices for Sets.xml and Minifigures.xml and update prices.json.

Uses only the Python standard library. Keys come from environment variables,
never from a file: BL_CONSUMER_KEY, BL_CONSUMER_SECRET, BL_TOKEN, BL_TOKEN_SECRET.
"""
import base64, hashlib, hmac, html, json, os, secrets, sys, time
import urllib.error, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

HERE = Path(__file__).resolve().parent
API = os.environ.get("BL_API", "https://api.bricklink.com/api/store/v1")
KEY_NAMES = ["BL_CONSUMER_KEY", "BL_CONSUMER_SECRET", "BL_TOKEN", "BL_TOKEN_SECRET"]


class AuthError(Exception):
    pass


def enc(s):
    return quote(str(s), safe="~")


def sign(method, url, params, consumer_secret, token_secret):
    """OAuth 1.0 HMAC-SHA1 signature."""
    pairs = "&".join(f"{k}={v}" for k, v in sorted((enc(k), enc(v)) for k, v in params.items()))
    base = "&".join([method, enc(url), enc(pairs)])
    key = f"{enc(consumer_secret)}&{enc(token_secret)}"
    return base64.b64encode(hmac.new(key.encode(), base.encode(), hashlib.sha1).digest()).decode()


def call(path, query, keys):
    url = API + path
    oauth = {
        "oauth_consumer_key": keys["BL_CONSUMER_KEY"],
        "oauth_token": keys["BL_TOKEN"],
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": str(int(time.time())),
        "oauth_nonce": secrets.token_hex(8),
        "oauth_version": "1.0",
    }
    oauth["oauth_signature"] = sign("GET", url, {**query, **oauth},
                                    keys["BL_CONSUMER_SECRET"], keys["BL_TOKEN_SECRET"])
    header = 'OAuth realm="", ' + ", ".join(f'{k}="{enc(v)}"' for k, v in oauth.items())
    full = url + ("?" + urlencode(query, quote_via=quote) if query else "")
    req = urllib.request.Request(full, headers={"Authorization": header})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise AuthError(f"HTTP {e.code}") from None
        raise
    # BrickLink reports errors inside the body, often with HTTP status 200.
    meta = body.get("meta", {})
    if meta.get("code") in (401, 403):
        raise AuthError(f"{meta.get('message')}: {meta.get('description')}")
    if meta.get("code") != 200:
        raise RuntimeError(f"{meta.get('code')} {meta.get('message')}: {meta.get('description')}")
    return body["data"]


API_TYPE = {"S": "SET", "M": "MINIFIG"}


def read_items():
    merged = {}
    files = [HERE / "Sets.xml", HERE / "Minifigures.xml"]
    for item in (i for f in files if f.exists() for i in ET.parse(f).getroot()):
        kind = item.findtext("ITEMTYPE")
        if kind not in API_TYPE:
            continue
        no = item.findtext("ITEMID")
        cond = item.findtext("CONDITION") or "U"
        sub = (item.findtext("SUBCONDITION") or "C") if kind == "S" else ""
        qty = int(item.findtext("QTY") or 1)
        key = f"{no}|{cond}|{sub}" if kind == "S" else f"M|{no}|{cond}"
        if key in merged:
            merged[key]["qty"] += qty
        else:
            merged[key] = {"key": key, "type": kind, "no": no, "cond": cond, "sub": sub, "qty": qty}
    return list(merged.values())


def fetch_price(kind, no, cond, currency, keys):
    """Average sold price over 6 months; asking price only if nothing sold."""
    for guide, basis in (("sold", "sold"), ("stock", "asking")):
        d = call(f"/items/{API_TYPE[kind]}/{no}/price",
                 {"guide_type": guide, "new_or_used": cond, "currency_code": currency}, keys)
        price = float(d.get("qty_avg_price") or 0)
        if price > 0:
            if d.get("currency_code") not in (None, currency):
                raise RuntimeError(f"got {d['currency_code']} instead of {currency}")
            return price, basis, int(d.get("total_quantity") or 0)
    return None


def main():
    settings = json.loads((HERE / "settings.json").read_text())
    currency, factor = settings["currency"], float(settings["incomplete_factor"])
    out = HERE / "prices.json"
    old = json.loads(out.read_text()) if out.exists() else {}
    if old.get("currency") != currency:
        old = {"sets": old.get("sets", []), "history": []}
        for s in old["sets"]:
            s.pop("each", None)
    previous = {s["key"]: s for s in old.get("sets", [])}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    keys = {k: os.environ.get(k, "").strip() for k in KEY_NAMES}
    missing = [k for k, v in keys.items() if not v]
    if missing:
        sys.exit("Missing secrets: " + ", ".join(missing))

    sets, updated = [], 0
    for s in read_items():
        was = previous.get(s["key"], {})
        for f in ("name", "image", "year", "each", "basis", "sample", "priced_on"):
            if f in was:
                s[f] = was[f]
        try:
            if "name" not in s:
                info = call(f"/items/{API_TYPE[s['type']]}/{s['no']}", {}, keys)
                s["name"] = html.unescape(info.get("name", s["no"]))
                img = info.get("image_url") or ""
                s["image"] = "https:" + img if img.startswith("//") else img
                s["year"] = info.get("year_released")
            found = fetch_price(s["type"], s["no"], s["cond"], currency, keys)
            if found:
                price, s["basis"], s["sample"] = found
                s["each"] = round(price * (factor if s["sub"] == "I" else 1), 2)
                s["priced_on"] = today
                updated += 1
            else:
                print(f"{s['no']}: no price data")
        except AuthError as e:
            sys.exit(f"BrickLink refused the keys ({e}). Check the four secrets and that the "
                     "token's IP and mask are both 0.0.0.0.")
        except Exception as e:  # keep the last known price for this set
            print(f"{s['no']}: {e}")
        if s["no"] in settings.get("paid", {}):
            s["paid"] = settings["paid"][s["no"]]
        sets.append(s)
        time.sleep(float(os.environ.get("BL_PAUSE", "0.3")))

    if not updated:
        sys.exit("No prices were fetched, so prices.json was left alone.")
    totals = {kind: round(sum(s["each"] * s["qty"] for s in sets
                              if s["type"] == kind and "each" in s), 2)
              for kind in API_TYPE if any(s["type"] == kind and "each" in s for s in sets)}
    history = []
    for h in old.get("history", []):
        if "total" in h:  # written before minifigures were added
            h = {"date": h["date"], "S": h["total"]}
        if h["date"] != today:
            history.append(h)
    history.append({"date": today, **totals})
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps({"currency": currency, "incomplete_factor": factor,
                               "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "sets": sets, "history": history}, indent=1))
    tmp.replace(out)
    print(f"Updated {updated} of {len(sets)} listings. Total {currency} {sum(totals.values()):,.2f}")


if __name__ == "__main__":
    main()
