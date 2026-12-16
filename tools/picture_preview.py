"""Draw sample post pictures (never posts). Prints each as a small base64 JPEG
so it can be checked from the workflow log."""
import base64, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pictures, newsbot
from PIL import Image

SAMPLES = [
    ("🔴🔴🔴 JUST IN: 🪙 Bitcoin is on track for its worst December quarter since 2018.", "🔴🔴🔴", ""),
    ("🔴🔴🔴 JUST IN: 🇺🇸 $930 billion has been wiped out from the US stock market today.", "🔴🔴🔴", ""),
    ("🟢🟢🟢 JUST IN: 🇺🇸 Nvidia shares jumped 6% after record data center sales.", "🟢🟢🟢", ""),
    ("🔴🔴🔴 JUST IN: 🇺🇸 Elon Musk sold $5 billion of Tesla stock.", "🔴🔴🔴", "Elon Musk"),
    ("🟡🟡🟡 JUST IN: 🇺🇸 The Fed held interest rates steady and said it will wait for more data.", "🟡🟡🟡", ""),
    ("🔴🔴🔴 JUST IN: 🇺🇸 Nvidia shares fell 5% after China banned its chips.", "🔴🔴🔴", ""),
    ("🟢🟢🟢 JUST IN: 🪙 Bitcoin jumped back above $50,000.", "🟢🟢🟢", ""),
    ("🔴🔴🔴 JUST IN: 🇺🇸 US inflation jumped to 3.4% in November, the highest in 2 years.", "🔴🔴🔴", ""),
]
for i, (text, mood, person) in enumerate(SAMPLES):
    photo = newsbot.person_photo(person) if person else ""
    path = pictures.pick(text, mood, photo)
    print(f"--- sample {i + 1}: {text}\n    picture: {path or 'NONE'}")
    if path:
        im = Image.open(path).convert("RGB"); im.thumbnail((900, 900))
        small = os.path.join(pictures.HERE, f"s{i}.jpg"); im.save(small, quality=72)
        os.rename(path, os.path.join(pictures.HERE, f"sample{i + 1}.png"))
        print(f"IMG{i + 1}:" + base64.b64encode(open(small, "rb").read()).decode())
