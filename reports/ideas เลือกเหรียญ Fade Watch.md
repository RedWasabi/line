# Deep research: ไอเดียเลือกเหรียญให้ดีกว่าเดิม (fade / short)

**วันที่:** 2 ธ.ค. 2026
**คำถาม:** มี idea ในการคัดเลือกเหรียญที่จะ short / เตือนว่าน่าจะลง ที่ดีกว่าวิธีปัจจุบันอีกไหม
**ฐานปัจจุบันใน repo:** Fade Watch (`fade_monitor.py`) ใช้ Bitget USDT-M perp, volume 24h ≥ $3.5M, เงื่อนไข pump แล้วหมดแรง (🎯) และ stalled (🕰️) + filter *Binance spot ≤ 2.3× Bitget perp* ซึ่งผ่าน IS / OOS / holdout แล้ว

---

## สรุปสั้น

- ยังไม่มีงานวิจัยที่ยืนยันว่า "เลือกเหรียญแบบ X แล้ว short ได้กำไร" โดยตรง แหล่งส่วนใหญ่เป็นบทความ/บล็อก ไม่ใช่ backtest ที่ตรวจสอบได้
- idea ที่คุ้มค่าทดสอบต่อมี 3 ตัวที่ **ต้นทุนต่ำ เพราะข้อมูลมีอยู่ใน repo แล้ว**: (1) MAX / lottery-demand, (2) perp premium เทียบ spot (basis), (3) อายุการ list
- idea ที่แรงในทางกลไกแต่ **ต้องหาข้อมูลเพิ่ม**: token unlock calendar
- ทุกตัวต้องผ่านเกณฑ์เดิมของ repo (IS → OOS → holdout, placebo, FDR) ก่อนนำไปใช้ เพราะงานก่อนหน้าแสดงว่าตัวกรองส่วนใหญ่ "เพิ่มโอกาสลง" ได้ แต่ไม่ได้ทำให้กำไรเฉลี่ยเป็นบวกชัดเจน

---

## Idea ที่แนะนำ (เรียงตามความคุ้มค่า)

### 1. MAX effect / lottery-demand (ทดสอบได้ทันที)
- **แนวคิด:** เหรียญที่มีแท่งรายวันพุ่งแรงสุดใน N วันล่าสุด (MAX) ดึงดูดคนซื้อแบบลุ้น และมักแพงเกินจริง จึงลงตามมา
- **หลักฐาน:** งานหลายชิ้นพบ MAX effect เชิงลบใน crypto ที่คุม IVOL แล้ว ([Özdamar et al., 2021](https://ideas.repec.org/a/spr/fininn/v7y2021i1d10.1186_s40854-021-00291-9.html); [Yadav, 2025](https://ideas.repec.org/a/eme/sefpps/sef-07-2024-0461.html)) แต่ [Li et al., 2021](https://ideas.repec.org/a/eee/finana/v77y2021ics1057521921001630.html) พบ "MAX momentum" กลับทิศ → **ผลขัดแย้ง ต้องทดสอบเอง**
- **ทำกับ repo:** ใช้แท่งรายวัน Bitget ที่โหลดไว้แล้ว (`research/backtest/filters/bitget_fade.py`) คำนวณ MAX = max daily return ใน 30 วัน เพิ่มเป็น feature แล้วดูว่าในกลุ่ม 🎯 / 🕰️ เหรียญ MAX สูงลงบ่อยกว่าจริงไหม (เทียบกับ placebo)

### 2. Perp premium เทียบ spot (basis) (ทดสอบได้ทันที)
- **แนวคิด:** ถ้า perp แพงกว่า spot มาก แปลว่าราคาถูกขับด้วย leverage ซึ่งกลับตัวง่ายกว่า filter spot-light ที่ใช้อยู่เป็นตัวแทนของแนวคิดเดียวกันนี้
- **หลักฐาน:** [He, Manela, Ross & von Wachter (arXiv:2212.06888)](https://arxiv.org/abs/2212.06888) แสดงว่า basis ใน crypto ใหญ่มากและ tradable แต่ **ยังไม่มีผลว่า basis ทำนายทิศทางราคาได้** → เป็นสมมติฐานใหม่ที่ต้องทดสอบ
- **ทำกับ repo:** ใช้ Bitget spot กับ perp ราคาปิดรายวัน (มีแล้วใน `data_bitget`) คำนวณ premium แล้วเทียบกับ filter เดิม ดูว่าเพิ่มข้อมูลจาก spot-light หรือไม่

### 3. อายุการ list (ทดสอบได้ทันที)
- **แนวคิด:** เหรียญที่เพิ่ง list ไม่นานมักขึ้นแรงตอนประกาศแล้วค่อยลงตามมา
- **หลักฐาน:** [Li et al.](https://www.cointelegraph.com/news/crypto-exchange-listing-conundrum-continues-why-newly-listed-tokens-crash) พบ abnormal return บวกในวันแรก แต่ข่าวอุตสาหกรรม (Blockworks: 22 จาก 42 listing ใหญ่ลงเกิน 45%) บอกว่าระยะยาวลง — **ตัวเลขระยะยาวมาจากข่าว ไม่ใช่งานวิจัย**
- **ทำกับ repo:** วันแรกของแท่งข้อมูล = วัน list ใช้ได้เลย ทดสอบ "อายุ < 90 วัน" เป็นตัวกรอง

### 4. Token unlock calendar (แรงในทางกลไก แต่ต้องหาข้อมูลเพิ่ม)
- **หลักฐาน:** การศึกษา 5,000+ unlock (อ้างใน [CryptoRank](https://cryptorank.io/insights/research/how-to-market-play-token-unlocks)) พบว่า unlock < 1% ของ circulating supply แทบไม่มีผล ส่วนชิ้นใหญ่มีผลชัด; การทดสอบ "short เหรียญที่ dilution สูง" ใน [MEXC research](https://blog.mexc.com/what-are-token-unlock-and-vesting-why-tracking-token-unlock-schedules-is-critical-for-investors/) **ไม่ได้กำไรหลังค่าใช้จ่าย** และแนะนำให้ใช้เป็น timing overlay แทน
- **ข้อจำกัด:** repo ไม่มีข้อมูล unlock; แหล่งข้อมูลที่ใช้ได้ต้องตรวจก่อนว่าให้ประวัติย้อนหลังครบ

### 5. คุณภาพ volume (ปรับ floor ที่มีอยู่ ไม่ใช่ alpha)
- **หลักฐาน:** [Cong, Li, Tang & Yang (Management Science, 2023)](https://nber.org/papers/w30783) พบว่า exchange ที่ไม่ถูกกำกับ wash trade เฉลี่ยเกิน 70% ของ volume ในข้อมูล 2019–2020 และ volume ปลอมทำให้ราคาบิดเบือนชั่วคราว
- **ความหมายกับ repo:** volume floor $3.5M ของ Bitget อาจปลอมได้ ควรใช้ feature "ขนาด trade เฉลี่ย / การกระจายขนาด trade" ที่มีอยู่แล้วใน backtest เป็นตัวกรองคุณภาพ ไม่ใช่แค่ตัวเลข volume

---

## ไม่แนะนำ (หลักฐานอ่อนหรือซ้ำกับที่ทำแล้ว)
- **Funding rate ลำพัง:** ทดสอบไปแล้วในรอบก่อน (เกณฑ์ funding ≤ 0.0058%) และแหล่งใหม่ก็ชี้ว่าต้องประกอบกับ OI และราคา
- **Open interest / market cap และ liquidation heatmap:** ไม่พบงานที่ทดสอบ hit rate; [LuxAlgo](https://www.luxalgo.com/library/concept/liquidation-clusters.md) ระบุว่า cluster เป็นการประมาณ ไม่ใช่ข้อมูลจริง
- **Cross-sectional reversal (ซื้อผู้แพ้):** [Dobrynskaya (2023)](https://www.cambridge.org/core/services/aop-cambridge-core/content/view/S0022109024000747) และ [arXiv:1903.06033](https://www.arxiv.org/pdf/1903.06033) สนับสนุน **การซื้อ** ผู้แพ้ ซึ่งเป็นฝั่งตรงข้ามกับ short ไม่ใช่ไอเดียเลือก short

---

## ข้อควรระวังก่อนนำไปใช้
1. **ค่าใช้จ่ายการ short:** funding ที่ต้องจ่ายตอน short และ borrow fee อาจกินกำไร ต้องรวมในการทดสอบ
2. **Multi-wave pump:** repo ระบุว่าการ short หลัง pump เสี่ยงที่สุดตอนราคาทำ high ใหม่ ไอเดียเลือกเหรียญควรมี stop หรือ filter ความแรงของ pump ด้วย
3. **Overfitting:** ทุกไอเดียใหม่ 5 ข้อรวมกันเพิ่มโอกาสเจอผลบวกหลอก ต้องใช้ FDR และ placebo แบบเดียวกับรอบ 15 ideas

## ลำดับทดสอบที่เสนอ
1. MAX (ข้อ 1) และอายุการ list (ข้อ 3) — ข้อมูลพร้อม ทดสอบใน `research/backtest/filters/` ตาม protocol เดิม
2. Basis (ข้อ 2) — ใช้ข้อมูล Bitget spot/perp ที่มี
3. คุณภาพ volume (ข้อ 5) — ตรวจการกระจาย trade ของ Bitget ก่อนแตะ floor
4. Unlock (ข้อ 4) — หาแหล่งข้อมูลก่อน ถ้าไม่มีประวัติครบ ไม่ควรทำ

## ผลการทดสอบ (ทำแล้ว 2 ธ.ค. 2026)

ทดสอบบน signal Bitget เดิม 2,884 รายการ (`research/backtest/filters/max_test.py`, ผลดิบ `bitget_max_results.txt`) ใช้ protocol เดิม: threshold จาก IS terciles, PASS ต้องทิศเดียวกันใน IS และ OOS, OOS CI ไม่คร่อม 0, BH FDR 10%

### 1. MAX (ตัวแปร: ผลตอบแทนสูงสุดรายวันใน 30 วันก่อนสัญญาณ) — **ไม่ผ่าน**
- 🕰️ stalled, เทียบกับตลาด (ตัววัด under30): MAX สูง ลงมากกว่าตลาดใน IS −11.7 pp, OOS −2.4 pp (CI คร่อม 0) — ทิศเดียวกับ lottery demand แต่ไม่มีนัยสำคัญใน OOS
- ตัววัด excess return เฉลี่ย: IS ได้ +4.7% (ทิศตรงข้าม) จึงไม่สรุปว่ามีผล
- 🎯 exhausted: n น้อยเกินและทิศไม่สม่ำเสมอ
- **สรุป:** ไม่ใช้เป็นตัวกรอง ถือเป็นสมมติฐานที่อ่อนมาก

### 2. อายุการ list — **กลับทิศจากที่คาด และผ่านในรายการ 🕰️ stalled**
- สมมติฐานตอนแรกคือ coin ที่ list ใหม่จะลงมากกว่า ข้อมูลกลับกัน: **coin ที่ list ≥ 378 วัน (ประมาณ 1 ปี) ได้ผลตอบแทนส่วนเกินเฉลี่ยต่ำกว่า coin ที่ list ใหม่** (ไม่ได้ต่ำกว่าตลาดโดยตรง ดูการแก้ไขด้านล่าง) โดยวัด mean excess ได้ดังนี้

| ช่วง | coin ≥378 วัน | coin <378 วัน |
|---|---|---|
| IS | 2.4% (n=128) | 10.0% (n=256) |
| OOS | 2.1% (n=757) | 9.6% (n=759) |
| HOLD | 0.9% (n=211) | 13.4% (n=99) |

- ผล PASS นี้ปรากฏใน `bitget_fade_results.txt` ตั้งแต่การรันรอบก่อน (ตัวแปร age ใช้เป็นตัวเปรียบเทียบใน `max_test.py` ด้วย)
- ทิศทางเดียวกันทั้ง 3 ช่วงรวม holdout (ซึ่งยังไม่เคยดูมาก่อน)
- **คุม pump size และขนาดแล้ว (`research/backtest/filters/control_test.py`, ผล `control_results.txt`):**
  - pump size = การขึ้นสูงสุดใน 60 วันก่อนสัญญาณ, ขนาด = volume เฉลี่ย 7 วัน (repo ไม่มีข้อมูล market cap ย้อนหลัง จึงใช้ volume แทน)
  - OLS ex30 ~ age≥378 + log(pump) + log(size): coef age = **−7.2 pp (IS, t −2.3), −6.7 pp (OOS, t −3.5), −13.1 pp (HOLD, t −1.2)**
  - ค่า coef ใกล้กับผลดิบ (−7.6 / −7.5 / −12.5 pp) จึง **pump size และขนาดไม่ได้อธิบายผลนี้**
  - แบ่งกลุ่ม 3×3 ตาม tercile: age≥378 ต่ำกว่า age<378 ใน 6/9 cell (IS), 8/9 (OOS), 6/9 (HOLD)
  - 🎯 exhausted: ไม่มีทิศที่สม่ำเสมอ จำนวนน้อยเกินไป
- **ข้อจำกัด:** t-stat ยังไม่ได้ cluster ตามสัปดาห์หรือตามเหรียญ สัญญาณทับซ้อนกันและมีการเคลื่อนไหวของตลาดร่วมกัน ค่า t จึงสูงเกินจริง HOLD ยังไม่มีนัยสำคัญ และ holdout ถูกดูไปแล้วในขั้นก่อนหน้า ผลนี้จึงเป็นทิศทางที่สม่ำเสมอ ไม่ใช่การยืนยันสุดท้าย
- **ข้อควรระวัง:** การทดสอบ "spot ≤ 0.17 และ age ≥ 378" เป็นการรวมตัวกรองหลังเห็นผลแล้ว (post-hoc) จึงเสี่ยงต่อการหลอกตัวเอง ผลของคู่นี้: IS 2.3% vs 8.6%, OOS −0.4% vs 7.3%, HOLD 2.9% vs 6.4%

### แนวทางต่อไป
- ทดสอบ age ≥ 378 ซ้ำบนข้อมูลใหม่หรือ exchange อื่นก่อนนำไปใช้ใน live
- ทดสอบซ้ำบนข้อมูลชุดใหม่ที่ยังไม่เคยดู (holdout รอบใหม่) พร้อม cluster standard error ตามสัปดาห์
- หา market cap ย้อนหลังเพื่อแทน volume proxy
- ถ้าจะเพิ่ม filter ต้องกำหนด threshold และ protocol ไว้ก่อนรัน ไม่ปรับหลังเห็นผล

## ตรวจสอบเชิงลึก: ขั้น A–G (3 ธ.ค. 2026)

> **แก้ไขการอ่านผลก่อนหน้า:** coin ที่ list ≥378 วันไม่ได้ underperform ตลาดโดยตรง ค่า mean ex30 ของกลุ่มนี้ยังเป็นบวก (Binance +3.6%, Bitget +2.4% ใน IS) เพียงต่ำกว่ากลุ่ม coin ที่ list ใหม่ (+10–12%) ความต่างนี้มาจากหางขวา (การ squeeze) มากกว่าการลงที่สม่ำเสมอ ดูข้อ E และ F ด้านล่าง

### A. ทำซ้ำบน Binance (รวมเหรียญที่ถูกถอด, ใช้ `onboardDate` จริง) — `age_binance.py`
- ทิศเดียวกันทั้ง 3 ช่วง: IS −8.3 pp, OOS −4.6 pp, HOLD −6.1 pp (ผลดิบ mean, กลุ่ม ≥378 ต่ำกว่า <378)
- ผลควบคุม pump60 + size: IS −9.3 pp (t −2.6 แบบ cluster สัปดาห์), OOS −3.3 pp (t −1.7), HOLD −6.3 pp (ไม่มีนัยสำคัญ)
- ผลลดลงเล็กน้อยเมื่อรวมเหรียญที่ถูกถอด → survivorship bias ทำให้ผลพองขึ้นเล็กน้อย แต่ไม่ได้เป็นตัวสร้างผล

### B. Cluster SE และ permutation — `age_checks.py`
- cluster ตามสัปดาห์และตามเหรียญ: ค่า t ต่างกันไม่มาก; Binance OOS ไม่ถึง 5%
- Permutation (สลับป้ายอายุภายในสัปดาห์เดียวกัน, 1000 รอบ, raw gap): Binance IS p = 0.012, OOS p = 0.014, HOLD p = 0.45; Bitget IS p = 0.003, OOS p = 0.002, HOLD p = 0.14

### C. Cutoff sweep (90–730 วัน) — ไม่ใช่ spike ที่ 378
- IS: gap เป็นลบและค่อนข้างคงที่ (−5 ถึง −8 pp) ตั้งแต่ประมาณ 270 ถึง 540 วัน, ใกล้ 0 หรือบวกที่ 120–240 วัน
- OOS: เป็นลบทุก cutoff ตั้งแต่ 240 ถึง 720 วัน (−2.4 ถึง −5.2 pp)
- HOLD: n เล็ก ค่าผันผวน แต่เป็นลบส่วนใหญ่ตั้งแต่ 270 วันขึ้นไป
- **สรุป:** ผลเป็น plateau ไม่ใช่ค่าที่เลือกมาเฉพาะจุด 378 เป็นจุดที่อยู่ในช่วงนี้

### D. แก้ truncation ของอายุ Bitget ด้วย onboard date
- 2,771 จาก 2,884 signal ของ Bitget มีวันที่ list บน Binance
- เมื่อใช้ onboard date ช่วง IS ผลขยายจาก −7.6 pp เป็น **−13.2 pp**; OOS −6.6 pp; HOLD −11.7 pp
- การใช้อายุจากแท่งแรกที่ดึงมา ทำให้เหรียญเก่าถูกนับว่าอายุน้อยลง และทำให้ผลถูกกลบ การแก้ไขนี้ไม่ได้ทำให้ผลหายไป
- ข้อมูล Binance: 1,248 จาก 4,242 signal (73 coin) มี truncation แต่ใช้ onboard date ได้ผลที่ถูกต้อง

### E. กำไรของการ short จริง — `age_checks.py`
ทดสอบ short ที่ราคาเปิดถัดไป ถือ 30 วัน รับ funding ของ Binance หัก fee 0.2% ไป-กลับ และเทียบกับการ short ตลาดในวันเดียวกัน (gross, ไม่มี fee/funding)

| ช่วง | กลุ่ม | n | mean สุทธิ | median | squeeze >+30% | short ตลาด (วันเดียวกัน) | ส่วนต่าง |
|---|---|---|---|---|---|---|---|
| ALL | ≥378 วัน | 1,942 | +7.6% | +14.5% | 9.0% | +11.1% | −3.6 pp |
| ALL | <378 วัน | 1,300 | −0.2% | +11.9% | 14.4% | +9.3% | −9.5 pp |

- กลุ่ม ≥378 วันมี squeeze น้อยกว่า (9% vs 14%) และ mean สูงกว่า แต่ **ยัง underperform การ short ตลาดธรรมดา** ในวันเดียวกัน
- ข้อความ "ลดความเสี่ยง squeeze" เป็นความจริงในเชิงสถิติ แต่ไม่ใช่สัญญาณว่า coin จะลง

### F. ตัวคูณการทดสอบหลายครั้ง
- นับ hypothesis ในไฟล์ผลก่อนหน้า: track1 232 + track2 252 + Bitget 144 + MAX 64 + combine 10 ≈ **700 บรรทัด** ยังไม่รวมชุดนี้
- การผ่าน FDR ก่อนหน้าทำภายในแต่ละรอบ ไม่ได้ทำข้ามรอบ
- Bonferroni ที่ ~700 รายการ ต้องใช้ p < 7e-5 ผลจาก permutation ทั้งหมด (p ≥ 0.002) ไม่ผ่านระดับนี้ ผลจึงไม่ผ่านการคุมการทดสอบหลายครั้งแบบเข้มงวด

### G. Pre-registration ของการทดสอบไปข้างหน้า (ยังไม่เริ่ม)
- กฎที่เสนอ: 🕰️ stalled ที่ `age ≥ 378 วัน` (วันเริ่ม list = วันที่ coin มี onboard date บน Binance หรือแท่งแรกบน Bitget ที่ไม่ถูกตัด)
- ตัววัด: ex30 เทียบตลาด median และ **squeeze share** (>+30% ใน 30 วัน) — ไม่ใช่ mean อย่างเดียว
- เกณฑ์ผ่าน: gap ของ median เป็นลบ และ squeeze share ต่ำกว่า < 378 วัน ใน ≥ 60 signal ไปข้างหน้า 30 วัน
- HOLD เดิมถูกใช้ไปแล้ว การทดสอบไปข้างหน้าเป็นการทดสอบ out-of-sample เพียงอย่างเดียวที่เหลืออยู่
- ต้องเพิ่ม log ลง `fade_monitor.py` ซึ่งเป็นการแก้โค้ด live จึงยังไม่ทำ

### ตรวจโค้ด backtest (audit) ก่อนยืนยันผล
- การสร้างสัญญาณ (`stale_bt.signals`, `exhausted_signals`): ใช้เฉพาะข้อมูลถึงวันสัญญาณ, เข้าซื้อ/short ที่ราคาเปิดวันถัดไป, ไม่พบ look-ahead, ระยะห่างสัญญาณ 30 วันต่อเหรียญทำงานจริง
- `test_features` (ตัดข้อมูลอนาคตแล้วค่าฟีเจอร์ต้องเท่าเดิม): ผ่าน 2/2
- **ยังไม่ได้ตรวจ:** ตัวเปรียบเทียบตลาด (median ของ liquid perps) ของ Bitget ใช้เฉพาะเหรียญที่ยังถูกจดทะเบียนอยู่ → มี survivorship bias; ค่าในไฟล์ cache ยังไม่ได้คำนวณใหม่จากศูนย์ทั้งหมด; การผ่าน FDR ก่อนหน้าทำภายในแต่ละรอบ
- **ข้อจำกัดที่ยอมรับ:** ไม่มี holdout ที่ยังไม่ถูกใช้แล้ว ทุกผลที่รายงานไว้ก่อนหน้าควรถือเป็นผลในตัวอย่างที่เคยเห็นแล้ว

### Forward test (เริ่มแล้ว)
- สคริปต์ `research/forward/forward_log.py` แยกจาก `fade_monitor.py` ไม่แก้โค้ด live
- บันทึกเฉพาะสัญญาณ 🕰️ stalled ที่วันสัญญาณ ≥ 3 ธ.ค. 2026; ผลสัญญาณแรกจะปรากฏประมาณ 2 วันหลังจากนั้น และผลรอบ 30 วันจะครบประมาณ 30 วันหลังสัญญาณ
- วิธีรัน: `python research/forward/forward_log.py` (วันละครั้ง) และ `--summary` เพื่อดูผล

### สรุป
- **ยืนยันได้:** ทิศทางของ gap ของ mean ทั้งสอง exchange และช่วงเวลา, plateau ตามอายุ, ไม่ถูกอธิบายด้วย pump หรือ volume, ได้ผลแข็งขึ้นเมื่อแก้อายุ Bitget
- **ไม่ผ่าน:** median และ share-worse ไม่แตกต่างกันอย่างสม่ำเสมอ (Binance OOS กลับทิศ), HOLD ไม่มีนัยสำคัญ, ไม่ผ่านการคุมการทดสอบหลายครั้ง, ยัง underperform การ short ตลาดธรรมดา
- **การตีความที่ถูกต้อง:** อายุ ≥378 วันลดหางขวา (squeeze) ของ 🕰️ stalled ได้บ้าง ไม่ได้เป็นสัญญาณว่าเหรียญจะลงมากกว่าตลาด
- **คำแนะนำ:** ไม่เพิ่มเข้า live list เป็นตัวกรองของ "เหรียญน่าจะลง" ถ้าต้องการ อาจใช้เป็นธงเตือน squeeze risk รอการทดสอบไปข้างหน้าก่อน

## แหล่งที่ใช้
- [Özdamar et al. 2021, Lottery-like preferences and the MAX effect](https://ideas.repec.org/a/spr/fininn/v7y2021i1d10.1186_s40854-021-00291-9.html)
- [Yadav 2025, MAX / IVOL / skewness in crypto](https://ideas.repec.org/a/eme/sefpps/sef-07-2024-0461.html)
- [Li, Urquhart, Wang & Zhang 2021, MAX momentum](https://ideas.repec.org/a/eee/finana/v77y2021ics1057521921001630.html)
- [He, Manela, Ross & von Wachter, Fundamentals of Perpetual Futures](https://arxiv.org/abs/2212.06888)
- [Cong, Li, Tang & Yang, Crypto Wash Trading (NBER w30783)](https://nber.org/papers/w30783)
- [Dobrynskaya 2023, cross-sectional reversal in crypto](https://www.cambridge.org/core/services/aop-cambridge-core/content/view/S0022109024000747)
- [CryptoRank, How to market play token unlocks](https://cryptorank.io/insights/research/how-to-market-play-token-unlocks)
- [MEXC research on unlock-based shorting](https://blog.mexc.com/what-are-token-unlock-and-vesting-why-tracking-token-unlock-schedules-is-critical-for-investors/)
- [Cointelegraph, exchange listing conundrum](https://cointelegraph.com/news/crypto-exchange-listing-conundrum-continues-why-newly-listed-tokens-crash)
- [LuxAlgo, liquidation clusters](https://www.luxalgo.com/library/concept/liquidation-clusters.md)

**หมายเหตุ:** แหล่งส่วนใหญ่ค้นจากผลค้นหาเบื้องต้น ยังไม่ได้เปิดอ่านวิธีการและช่วงข้อมูลเต็มทุกชิ้น ตัวเลขที่อ้างจึงเป็นแนวทาง ไม่ใช่ผลที่ยืนยันแล้วสำหรับ repo นี้
