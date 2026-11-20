"""One-shot diagnostic for optional no-key public feeds."""
from public_data import PublicDataHub


def main():
    print("BTCUSD Super Agent - Optional Public Feed Check")
    print("These feeds are confirmation-only. Failures do not stop MT5 scanning.\n")
    hub=PublicDataHub(enabled=True,timeout=5.0)
    snap=hub.refresh_once(); hub.stop()
    for name,row in snap["feeds"].items():
        price=(row.get("data") or {}).get("price")
        detail=f"price={price}" if price is not None else row.get("error") or "no data"
        print(f"{name:12} {row['status']:8} {detail}")
    print(f"\nOnline: {snap['online']}/{snap['total']}")
    print(f"Reference price: {snap.get('reference_price')}")
    print("A partial result is normal. The scanner uses available sources and keeps MT5 running.")

if __name__=="__main__": main()
