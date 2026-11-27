# إزاي تستكشف داتا صحيح مسلم

الكتاب 711 على الشاملة (الطبعة التركية): 9037 صفحة، 7712 رواية، 2001 راوي. الأرقام والأوامر هنا متجربة يوم 2026-11-27.

## 0. قبل أي أمر

ادخل فولدر `pipeline` جوه مشروع hadathna-mcp. كل الأوامر اللي بعده بتتشغل من هناك.

```bash
cd pipeline
```

الأوامر بتستخدم jq، وهو موجود على الجهاز.

## 1. فرّق بين 4 أرقام

| الرقم | معناه | مكانه في الداتا | مثال |
|---|---|---|---|
| رقم الحديث | ترقيم محمد فؤاد عبد الباقي، المطبوع بين قوسين | الـ field اسمه `numbers` | 8 |
| رقم الصفحة | آخر رقم في لينك الشاملة | الجزء التاني من `report_id`، ومعاه الملف `segments.jsonl` | 80 |
| الترتيب جوه الكتاب | الرقم اللي قبل الشرطة في `١ - (٨)` | الـ field اسمه `parts[].local_number` | 1 |
| رقم الراوي | رقم الراوي على الشاملة | الـ field اسمه `rawi_id` | 6792 |

الـ `report_id` زي `711:80:1` معناه: الكتاب، وصفحة بداية الرواية، ومكان بدايتها جوه نص الصفحة.

**مهم:** رقم الصفحة ماينفعش مع `numbers`. لو كتبت `index(218)` هتاخد الحديث رقم 218، مش صفحة 218. للصفحة فيه أمر لوحده في القسم 4.

## 2. الملفات

| الملف | فيه إيه | تفتحه إمتى |
|---|---|---|
| الملف `data/gold/shamela_v2/711/review.md` | كل رواية بنصها ورواتها ولينك صفحتها | مراجعة بالعين |
| الملف `data/gold/shamela_v2/711/reports.jsonl` | رواية في كل سطر (الناتج النهائي) | أوامر وكود |
| الملف `data/silver/narrators.jsonl` | راوي في كل سطر: بياناته وأقوال العلماء فيه | لما تعوز تعرف الراوي |
| الملف `data/silver/711/pages.jsonl` | الصفحة زي ما هي: النص وأماكن الروابط | لما تشك في رواية |
| الملف `data/gold/shamela_v2/711/segments.jsonl` | قطع النص قبل التجميع، وصفحات كل قطعة | أمر البحث بالصفحة |
| الفولدر `data/bronze` | الـ HTML الأصلي مضغوط | لتتبع غلط في القراءة |

الملف `relations.jsonl` بيقول أنهي قطع اتجمعت في رواية واحدة. الملف `muslim-sample-review.md` عينة قديمة، سيبه.

## 3. شكل الرواية

| الـ field | معناه |
|---|---|
| الـ `report_id` | معرّف الرواية |
| الـ `numbers` | أرقام الأحاديث، وممكن تبقى أكتر من رقم أو فاضية |
| الـ `parts` | كل رقم وترتيبه جوه الكتاب |
| الـ `path` | الكتاب وبعده الباب |
| الـ `text` | نص الرواية بالتشكيل |
| الـ `narrators` | رواة النص، كل راوي مرة واحدة بترتيب ظهوره |
| الـ `flags` | تنبيهات على الرواية |

وكل عنصر جوه `narrators`:

| الـ field | معناه |
|---|---|
| الـ `rawi_id` | رقم الراوي، أو `null` لو الرابط عام زي «رجل» |
| الـ `name_in_chain` | الاسم زي ما ورد في النص |
| الـ `name_in_chain_plain` | الاسم من غير تشكيل |
| الـ `zone` | موضعه: `sanad` أو `matn` أو `unknown` |
| الـ `before_text` | الكلام اللي قبل الاسم، زي «حدثنا» |
| الـ `id_status` | القيمة `page_link` يعني الرقم من رابط الصفحة، و`unlinked` يعني مفيش رقم |

## 4. الأوامر

### حديث برقمه، للقراءة

غيّر الرقم 8 لأي حديث.

```bash
jq -rn --slurpfile n data/silver/narrators.jsonl --argjson hadith 8 '
  ($n | INDEX(.id)) as $p
  | inputs | select(.numbers | index($hadith))
  | "\nرواية \(.report_id)  https://shamela.ws/book/\(.book_id)/\(.report_id | split(":")[1])",
    .text,
    (.narrators[] | "- \(.name_in_chain_clean) | \(.rawi_id // "null") | \($p[.rawi_id // ""].fields["الرتبة عند ابن حجر"] // "-")")
' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف 4 روايات للحديث 8. تحت كل رواية رواتها: الاسم، ورقم الراوي، ورتبته عند ابن حجر.

### حديث برقمه، الـ JSON كامل

```bash
jq 'select(.numbers | index(8))' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف نفس الـ 4 روايات بكل الـ fields.

### صفحة أو كذا صفحة من اللينك

حط أرقام الصفحات في `pages`. صفحة واحدة تتكتب `[218]`.

```bash
jq -rn --slurpfile s data/gold/shamela_v2/711/segments.jsonl --argjson pages '[218,3792,4195,4196]' '
  ($s | map(select(any(.spans[]; .[0] | IN($pages[]))) | .segment_id) | INDEX(.)) as $ids
  | inputs | select(any(.segment_ids[]; $ids[.]))
  | "\(.report_id) | رقم الحديث: \(.numbers | join(" و ")) | الترتيب: \([.parts[].local_number] | join(" و ")) | رواة: \(.narrators | length) | \(.text[0:60])"
' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف 4 سطور، رواية لكل صفحة من الأربعة. الأمر بيجيب كمان الرواية اللي بدأت قبل الصفحة وكمّلت فيها. صفحة فيها عنوان بس مش هترجّع حاجة.

### صفحة واحدة برقمها

نفس الأمر، بس القيمة رقم من غير أقواس. غيّر 218.

```bash
jq -rn --slurpfile s data/gold/shamela_v2/711/segments.jsonl --argjson page 218 '
  ($s | map(select(any(.spans[]; .[0] == $page)) | .segment_id) | INDEX(.)) as $ids
  | inputs | select(any(.segment_ids[]; $ids[.]))
  | "\(.report_id) | رقم الحديث: \(.numbers | join(" و ")) | الترتيب: \([.parts[].local_number] | join(" و ")) | رواة: \(.narrators | length) | \(.text[0:60])"
' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف سطر واحد: `711:218:1`، الحديث 57.

### كل بيانات الرواية برقم الصفحة

غيّر 218، وسيب النقطتين اللي بعده.

```bash
jq 'select(.report_id | startswith("711:218:"))' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف الرواية بكل الـ fields. الأمر ده بيجيب الروايات اللي **بدأت** في الصفحة بس. في 33 صفحة من 7689 فيه رواية بدأت قبلها، فاستخدم الأمر ده:

```bash
jq -n --slurpfile s data/gold/shamela_v2/711/segments.jsonl --argjson page 218 '
  ($s | map(select(any(.spans[]; .[0] == $page)) | .segment_id) | INDEX(.)) as $ids
  | inputs | select(any(.segment_ids[]; $ids[.]))
' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف كل رواية ليها نص في الصفحة، بكل الـ fields.

### رواية واحدة بالمعرّف

خد المعرّف من أي أمر فوق.

```bash
jq 'select(.report_id == "711:218:1")' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف رواية واحدة بكل الـ fields.

### نص الصفحة وروابطها، للمقارنة

النص:

```bash
jq -r 'select(.page_id == 80) | .body' data/silver/711/pages.jsonl
```

هتشوف نص الصفحة 80 من غير الحواشي.

الأسماء اللي عليها رابط، ورقم كل واحد:

```bash
jq -r 'select(.page_id == 80) | .body as $b | .links[] | "\($b[.start:.end]) | \(.id)"' data/silver/711/pages.jsonl
```

هتشوف 12 رابط في صفحة 80. قايمة روايتها فيها 9، لأن 3 رواة اتكرروا والقايمة بتكتب الراوي مرة.

افتح نفس الصفحة على الموقع:

```bash
open "https://shamela.ws/book/711/80"
```

### بيانات راوي برقمه

```bash
jq -r 'select(.id == "6792") | .name, (.fields | to_entries[] | "\(.key): \(.value)")' data/silver/narrators.jsonl
```

هتشوف بيانات وكيع: الكنية، والنسب، وتاريخ الوفاة، والرتبة. رقم الراوي هنا بين علامتين تنصيص لأنه نص.

أقوال العلماء فيه:

```bash
jq -r 'select(.id == "6792") | .jarh_wa_tadil[] | "\n## \(.scholar)", .quotes[]' data/silver/narrators.jsonl
```

هتشوف اسم كل عالم وتحته أقواله.

### دوّر على راوي بالاسم

اكتب جزء من الاسم من غير تشكيل.

```bash
jq -r 'select(.name | contains("وكيع بن الجراح")) | "\(.id) | \(.name)"' data/silver/narrators.jsonl
```

هتشوف: رقم 6792 واسمه.

### كل روايات راوي معين

```bash
jq -r 'select(any(.narrators[]; .rawi_id == "6792")) | "\(.report_id) | \(.numbers | join(" و "))"' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف 340 سطر لوكيع.

### دوّر بكلمة في النص

الأمر بيشيل التشكيل قبل البحث. الهمزات لازم تكتبها صح.

```bash
jq -r 'select(.text | gsub("[\u064B-\u065F\u0670\u0640]"; "") | contains("الأعمال بالني")) | "\(.report_id) | \(.numbers | join(" و "))"' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف رواية واحدة: `711:5879:1`، الحديث 1907.

### الكتب وعدد روايات كل كتاب

```bash
jq -rn 'reduce inputs as $r ({}; .[$r.path[0] // "-"] += 1) | to_entries[] | "\(.key) | \(.value)"' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف 56 سطر بترتيب الكتاب، أولهم المقدمة.

روايات كتاب واحد:

```bash
jq -r 'select(.path[0] == "كتاب الطهارة") | "\(.report_id) | \(.numbers | join(" و "))"' data/gold/shamela_v2/711/reports.jsonl
```

هتشوف 151 رواية.

ماتعدّش النص العربي بـ `uniq` على الـ Mac. جربته ودمج أسماء كتب مختلفة في سطر واحد.

### روايات تستاهل المراجعة

| الـ flag | معناه | العدد |
|---|---|---|
| الـ `introduction` | من المقدمة، وتقطيعها غير موثوق | 87 |
| الـ `transmitter_addition` | فيها زيادة من راوي نسخة الكتاب لسه مااتفصلتش | 16 |
| الـ `open_start` | نص بادئ من غير رقم ولا سند، وهو أول نص في الكتاب | 1 |

```bash
jq -r 'select(.flags | index("transmitter_addition")) | "\(.report_id) | \(.numbers | join(" و "))"' data/gold/shamela_v2/711/reports.jsonl
```

روايات من غير رقم بره المقدمة، وهتشوف 6:

```bash
jq -r 'select(.numbers == [] and (.flags | index("introduction") | not)) | .report_id' data/gold/shamela_v2/711/reports.jsonl
```

ملاحظات الترقيم: الأمر بيقرا بس. هتشوف بعد حوالي 30 s قايمة آخرها `55 problems`.

```bash
python3 check.py 711
```

### احفظ الناتج في ملف

الـ terminal ساعات بيبعتر العربي. ضيف `>` واسم ملف في آخر أي أمر، وافتح الملف.

```bash
jq 'select(.numbers | index(8))' data/gold/shamela_v2/711/reports.jsonl > data/out.json
open -e data/out.json
```

هتشوف الملف مفتوح في TextEdit.

## 5. إزاي تراجع رواية

1. هات الحديث بأمر «حديث برقمه»، وافتح اللينك اللي فوق الرواية.
2. قارن أول النص وآخره بالصفحة: الرواية لازم تبدأ وتنتهي في نفس المكان.
3. دوس على كام اسم في الصفحة: الرقم في لينك الراوي لازم يساوي `rawi_id`.
4. قارن رقم الحديث المطبوع بين قوسين بـ `numbers`.

## 6. صفحات فيها أخطاء طباعة محتملة

الرقم الغريب مطبوع في نص صفحة الشاملة نفسها، والسكريبت نقله زي ما هو. عمود «الغالب» استنتاج من الجيران، والقرار محتاج حد يراجعه. مفيش حاجة اتغيرت.

| الصفحة | المطبوع | اللي قبله وبعده | الغالب |
|---|---|---|---|
| صفحة [218](https://shamela.ws/book/711/218) | الترتيب 497 | قبله 103 وبعده 105 | المفروض 104 |
| صفحة [3792](https://shamela.ws/book/711/3792) | الترتيب 631 | قبله 360 وبعده 362 | المفروض 361 |
| صفحة [4195](https://shamela.ws/book/711/4195) | رقم الحديث 1736 | قبله 1436 وبعده 1437 | المفروض 1436 |
| صفحة [4196](https://shamela.ws/book/711/4196) | رقم الحديث 1736 | قبله 1436 وبعده 1437 | المفروض 1436 |

## 7. حدود الداتا

- **موضع الراوي:** 9529 عنصر من 46,919 قيمته `unknown`.
- **أسماء من غير رابط:** مش موجودة في القايمة.
- **تعريف الراوي:** الرقم جاي من الموقع، ومحدش راجع صحته.
- **الإحالات:** «بمثله» و«نحوه» مش مربوطين بالمتن الأصلي.
- **أرقام ناقصة:** الأحاديث 2633 و2822 و2874 مالقيتهاش في أي صفحة محفوظة.
- **النشر:** اسأل مشروع الشاملة قبل ما تنشر النصوص أو بيانات الرواة.
