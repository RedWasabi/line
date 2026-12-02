# Backtest Fade Watch บนข้อมูล Bitget

วันที่: 2 ธ.ค. 2026 · โค้ด: `research/backtest/filters/download_bitget.py`, `bitget_fade.py` · ผลดิบ: `research/backtest/filters/bitget_fade_results.txt`

## คำถาม
ถ้าบอทใช้ข้อมูลจาก Bitget แทน Binance Futures (ซึ่งถูกบล็อก HTTP 451 บน GitHub Actions) รายการ 🎯 exhausted / 🕰️ stalled และ filter Spot/Futures ยังใช้ได้ไหม

## ข้อมูล
- Bitget USDT-M perps 464 ตัว (ตัด stock/RWA `isRwa=YES` ออก), แท่งรายวันแบบ 00:00 UTC (`1Dutc`), ย้อนหลังถึงกลางปี 2021
- Bitget spot 349 ตัว, Binance spot จากชุดข้อมูลเดิม
- Funding จาก Binance (Bitget ให้ย้อนหลังแค่ ~3 เดือน)
- Volume ของ Bitget perp ≈ **7.1%** ของ Binance perp (median จาก 30,136 คู่วัน) → เกณฑ์ volume ขั้นต่ำถูกย่อตามสัดส่วนนี้
- ช่วงเวลาเหมือนเดิม: IS < 2024, OOS 2024 → พ.ค. 2026, HOLD มิ.ย. → พ.ย. 2026

## ผลหลัก (ตัวชี้วัด: % ที่แย่กว่าตลาดใน 30 วัน, ตลาด = median เหรียญ liquid บน Bitget)

| รายการ / filter | IS | OOS | HOLD |
|---|---|---|---|
| 🎯 exhausted ทั้งหมด | 56% (n 72) | 61% (424) | 71% (112) |
| 🎯 + Bitget spot ≤ 17% ของ Bitget perp | 56% | 59% | 69% |
| 🎯 + **Binance spot ≤ 2.3× Bitget perp** | **80%** vs 46% (n 20) | **71%** vs 54% (164) | **86%** vs 61% (43) |
| 🕰️ stalled ทั้งหมด | 51% (n 384) | 52% (1516) | 57% (310) |
| 🕰️ + Bitget spot ≤ 17% | 57% vs 46% | 57% vs 50% | 59% vs 56% |
| 🕰️ + **Binance spot ≤ 2.3× Bitget perp** | **64%** vs 49% (n 55) | **58%** vs 50% (425) | **60%** vs 55% (149) |

("vs" = เหรียญที่เหลือในรายการเดียวกัน)

## สิ่งที่พบ
1. **รายการเดิมยังทำงานบน Bitget** — exhausted แย่กว่าตลาด 61–71% (Binance เดิม 66–73%), stalled ≈ ตลาดเหมือนเดิม
2. **Spot ของ Bitget เองไม่ใช่ตัวกรองที่ดีสำหรับ exhausted** — Bitget spot บางมากและไม่สม่ำเสมอ (median share 10%) จึงแยกไม่ออก
   ใช้ได้กับ stalled (ผ่าน IS+OOS ด้วยเกณฑ์ 0.17 เดิม) แต่ใน HOLD ห่างกันแค่ 3 จุด
3. **ตัวที่ดีที่สุด = Binance spot ÷ Bitget perp ≤ 2.3** — ใช้ได้ทั้งสองรายการและทั้งสามช่วง
   2.3 × 0.071 ≈ 0.16 คือ **กฎเดิม "spot ≤ 17% ของ futures" ที่แปลงมาวัดกับ Bitget** ไม่ใช่ตัวเลขที่ fit ใหม่
   ข้อมูลทั้งสองแหล่งเข้าถึงได้จาก GitHub Actions (`data-api.binance.vision` + `api.bitget.com`)
4. Funding 7d ต่ำ (≤0.0058%) ช่วย exhausted ใน OOS/HOLD แต่ไม่ผ่าน IS — ใช้เป็นข้อมูลประกอบเท่านั้น
5. Placebo ไม่ผ่านทุกตัว → เกณฑ์ไม่หละหลวม

## ข้อจำกัด
- **Survivorship bias**: Bitget ให้เฉพาะสัญญาที่ยังลิสต์อยู่ เหรียญที่ตาย/ถูกถอดหายไป → ผลน่าจะ *ดูดีน้อยกว่าความจริง* สำหรับการหาเหรียญที่จะลง
- IS ของ exhausted มีแค่ 72 สัญญาณ (filter เหลือ 20) — ความมั่นใจมาจาก OOS/HOLD เป็นหลัก
- Funding ใช้ของ Binance; เหรียญที่มีแค่บน Bitget ไม่มีค่า funding

## คำแนะนำ
สลับบอทเป็น **Bitget futures + Binance spot**:
- สัญญาณ exhausted/stalled, volume futures, ราคา → Bitget (ไม่โดน 451 และเป็นตลาดที่ผู้ใช้เทรด)
- ⭐ Spot-light = Binance spot 7 วัน ÷ Bitget perp 7 วัน ≤ 2.3 (ไม่มี Binance spot → ไม่ได้ ⭐)
- ตัดหุ้น/RWA ด้วย `isRwa` จาก Bitget contracts (แทน `fapi_fallback.json`)
- fade score ของ alert ระยะสั้น (`alert_score.py`) ยังพึ่ง trade count/taker ของ Binance — Bitget ไม่มี จึงต้องคงไว้แบบปิดตัวเองเมื่อโดนบล็อก หรือทำเวอร์ชัน Bitget แยก (ยังไม่ได้ backtest)
