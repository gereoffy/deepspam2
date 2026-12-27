# eml2str.py – modul leírás

Önálló (csak standard libet használó) e-mail / MIME feldolgozó modul. Fő célja, hogy egy nyers
`.eml` üzenetből (bytes) **olvasható, tiszta szöveget** állítson elő (pl. spamszűrő / ML
osztályozó bemenetének), de tartalmaz MIME-fa elemzőt, HTML→szöveg konvertert, fejléc-dekódolót,
mbox-olvasót és tokenizálót is.

Az `email` standard csomagot szándékosan **nem** használja: saját, toleráns parser van benne,
ami a hibás/"törött" leveleket is feldolgozza.

## Opcionális függőségek

| Modul | Flag | Mire kell |
|---|---|---|
| `striprtf.rtf_to_text` | `rtf_support` | `application/rtf` / `text/rtf` részek és TNEF-ben lévő RTF body szöveggé alakítása. Ha nincs telepítve, vagy kivételt dob, a beépített `rtf_fallback_text()` dolgozik helyette (`rtf_to_text_safe()`), így az RTF részek striprtf nélkül is feldolgozódnak (az `rtf_support` flaget csak a `rtf_to_text_safe()` nézi). |
| `tnef_mini.parse_tnef_body` | `tnef_support` | `application/ms-tnef` (Outlook `winmail.dat`) részek feldolgozása |

Ha az import nem sikerül, a flag `False`. A TNEF részeket ekkor az `eml2str()` / `get_mimedata()` kihagyja,
az RTF részeket viszont a beépített kinyerővel feldolgozza.

---

## Globális konstansok

| Név | Típus | Leírás |
|---|---|---|
| `codec_aliases` | `dict[str, str]` | A Python által nem ismert karakterkészlet-nevek (pl. `x-cp1250`, `ks_c_5601-1989`, `x-mac-ce`, a striprtf nem létező `mac_*` nevei) → Python codec-nevek. A modul betöltésekor `codecs.register()`-rel regisztrált codec-kereső kezeli őket, így *bármelyik* `decode()` / `codecs.lookup()` felismeri őket (a striprtf-ben is), kis- és nagybetűtől függetlenül. |
| `charset_overrides` | `dict[str, str]` | Szándékos felülírások olyan nevekre, amiket a Python is ismer, de másképp dekódolna: a `latin1`/`iso-8859-1`/`us-ascii` → `windows-1252`, `iso-8859-9` → `windows-1254`, `gb2312` → `gbk`, `utf-16` → `utf-16le` stb. Csak a modul saját dekódolásainál érvényes, a `charset_name()`-en keresztül (globálisan nem írható át, mert pl. az `email` modul a pontos latin-1-re épít). |
| `charset_name(cset)` | függvény | MIME / HTML charset név → a dekódoláshoz használandó név (a `charset_overrides` alkalmazása; `None`/üres változatlan). |
| `invalid_charrefs` | `dict[int, str]` | Kódpont → helyettesítő karakter. A `0x80–0x9F` tartományt cp1252 szerint értelmezi, kivéve a `0x88`-at: az cp1252-ben a `ˆ` módosító (`U+02C6`), ami önálló karakterként nem fordul elő, cp1250-ben nincs, cp1251-ben viszont `€`, ezért `€` lesz (a hamis cp1251 címkés, UTF-8 `mixed`-del dekódolt levelek `€`-ja így megmarad; a HTML `&#136;` a HTML5 tábla szerint továbbra is `ˆ`). A `NUL`/`NBSP` szóközzé, a soft hyphen üressé válik, és a magyar `ő/Ő/ű/Ű` latin1-es "rossz" megfelelőit (`õ, Õ, û, Û`) latin2-es betűkre javítja. A `0x100` feletti bejegyzések a láthatatlan (nulla szélességű) karakterek (`U+034F`, `U+200B–200F`, `U+202A–202E`, `U+2060–2064`, `U+2066–206F` bidi-izolátorok és elavult formázók, `U+FE0E/FE0F`, `U+FEFF`; a spamszűrő tokenizerének / `widechars.ZERO_WIDTH_CF` listája és a bidi-izolátorok), ezeket a `fix_chars()` eldobja; a `U+2028/2029` sor-/bekezdéselválasztó sortörés (`\n`) lesz, mint a `<br>`/`<p>` a `html2text()`-ben, a keskeny szóközök (`U+2009`, `U+200A`, `U+202F`) pedig sima szóköz; a `mixed` hibakezelőt nem érintik, az csak bájtokkal dolgozik. |
| `_FIX_TABLE` | `dict[int, str]` | A teljes `invalid_charrefs` másolata, a `fix_chars()` táblája. |
| `_FIX_MAP`, `_FIX_RE` | `dict[str, str]`, regex | A `fix_chars()` ezekkel cserél: karakter → csere szótár, és a tábla összes kulcsa egy karakterosztályban. Mindkettő importkor épül a `_FIX_TABLE`-ből, a tábla módosításakor máshoz nem kell nyúlni. |
| `_MOJI_EXTRA` | `str` | A `fix_mojibake()` további célkarakterei az ékezetes betűkön túl: a Latin-1 `A1–BF` blokk jelei (`¡ ¢ £ § ° ± « » ¿ © · ®`…: `Â¢`, `Â£`, `Â«`), a cp1252 írásjelei `’ ‘ ‚ – — „ “ ” ‹ › … • ‡ ‰ € ™ ˆ ˜ ƒ` (`â€™`, `â€ž`, `â„¢`, `â‚¬`…; a `†` nincs köztük, mert az alakja `â€` + nbsp/szóköz, ami csonka mojibake után is előfordul), a `❤` (`âť¤`), a `U+FFFD` csere-karakter, a VS15/VS16 emoji-szelektorok (`ï¸Ź`; a `translate` utána eldobja), a nbsp (`Â` + nbsp, `Ã‚Â` + nbsp) és a tipográfiai szóközök `U+2000–200A`, `U+202F` (`â€‰`, `â€Š`); a nbsp és a keskeny szóközök a `translate`-ben sima szóközzé válnak. |
| `_MOJI`, `_MOJI_RE`, `_MOJI_LEADS` | `dict[str, str]`, `re.Pattern`, `set[str]` | A `_ACCENT_LETTERS` + `_MOJI_EXTRA` karakterek UTF-8 bájtjainak hibásan dekódolt alakjai a `fix_mojibake()`-hez (947 alak, pl. `Ã¡` → `á`, `Ăˇ` → `á`, `Å‘` → `ő`, `â€™` → `’`, `Ã¯Â¿Â½` → `U+FFFD`). Az egyszeres alakok a bájtonkénti lehetséges leolvasások (`_moji_byte_alts()`: nyers latin1 `chr()`, cp1252, cp1250, `invalid_charrefs`) minden kombinációja (`_moji_forms(b, full=True)`), mert egy szövegen belül is keveredhetnek: a HTML `&#128;` a HTML5 tábla szerint `€`, de a `&#157;` nyers `U+009D` (`â€\x9d` → `”`), vagy a vezető bájt cp1250 szerint `Ă`, a folytató nyers C1 (`Ă\x96` → `Ö`, `Ă\x81` → `Á`). A dupla mojibake (az egyszeres alak újra UTF-8 → kódlap körre) csak egész kódlapos alakokkal (latin1, cp1252, cp1250, `mixed`), különben robbanna a tábla. Két célkarakternek nem lehet közös alakja (assert), kivéve két szóközt: a `U+2000` és a `U+2008` alakja egyaránt `â€€` (a `0x80` és a `0x88` is `€`), az az elsőként felvett `U+2000` marad. A regex pontosan ezeket illeszti, a hosszabbat előbb. |
| `BOMS` | `tuple` | BOM → kódlap (`utf-8`, `utf-32-le/be`, `utf-16-le/be`; a `utf-32-le` a vele azonosan kezdődő `utf-16-le` előtt). A `decode_payload()` használja. |
| `_SHIFT_CODECS` | `dict[str, bytes]` | A 7 bites, shift-szekvenciás kódlapok kanonikus neve → a shift-jelölő bájt (`safe_decode()`: jelölő nélkül a kódlapot figyelmen kívül hagyja). |
| `_ASCII_PROBE` | `bytes` | Próbaszöveg az `ascii_compatible()`-hez: a utf-7 (`+x-`), hz (`~~`), iso-2022 (`ESC $ B`) és utf-16/32 (páratlan hossz) mind elrontja. |
| `_ACCENT_LETTERS` | `str` | A magyar és a hiányzó német ékezetes betűk (`áéíóöőúüűÁÉÍÓÖŐÚÜŰäÄß`): ebből épül a `_ACCENT_U8` és a `_MOJI` is. |
| `_ACCENT_U8` | `re.Pattern` | A `_ACCENT_LETTERS` UTF-8 bájtpárjai (kezdőbájtonként csoportosítva) az `is_utf8_mixed()`-hez. |
| `rtf_token_re`, `rtf_skip_groups`, `rtf_transparent_groups`, `rtf_fcharset_cp`, `rtf_font_re`, `rtf_special_words`, `rtf_special_syms` | | Az `rtf_fallback_text()` tokenizáló regexe, a kihagyandó (nem szöveg) csoportok, a szöveget tartalmazó `\*`-os csoportok (`shpinst`, `do`: szövegdobozok, `footnote`: lábjegyzet), a `\fcharsetN` → kódlap tábla, a fonttábla `\fN` bejegyzéseit kereső regex (`rtf_font_codepages()`), és a nevesített írásjelek / szimbólumok leképezése. |
| `INLINE_TAGS` | `set[str]` | A `html2text()` soron belüli tagjei, amik nem törik meg a szót (nem kerül szóköz a helyükre); lásd ott. |
| `HTML_TAGS`, `SPACE_TAGS` | `set[str]` | Az ismert HTML elemek a `tag_type()` szerinti névvel, és közülük a nem soron belüliek (`HTML_TAGS - INLINE_TAGS`): ezek helyére kerül szóköz, ha nem sortörést adnak. Ami nincs a `HTML_TAGS`-ben, az ismeretlen, soron belüli elem; lásd a `html2text()`-nél. |
| `PRE_TAGS` | `set[str]` | A `html2text()` whitespace-megőrző elemei (`pre`, `textarea`, `listing`, `xmp`): bennük a sorvég sortörés; lásd ott. |
| `BLOCK_TAGS`, `P_CLOSERS` | `set[str]` | A `html2text()` blokk-elemei (nyitó és záró tagjuk sortörés) és közülük azok, amelyek nyitó tagja implicit lezárja a `<p>`-t; lásd ott. |
| `HIDE_ENDERS` | `dict[str, set[str]]` | A `html2text()` rejtett elemeihez: elem → azok a nyitó tagek, amelyek implicit lezárják (`p`, `td`, `th`, `tr`, `li`; a záró tagjuk elhagyható); lásd ott. |
| `_NL_RE`, `_nl_count()` | `re.Pattern`, függvény | A `html2text()` sortörés-jelölőinek (`<BR>`, `<P>`, `<B>`) futama → sortörések száma: a `<BR>`-ek száma + 2, ha van `<P>`, különben 1, ha van `<B>`. |
| `LINK_ATTRS` | `dict[str, str]` | HTML tag → attribútum, amiből URL-t kell kinyerni (`a/href`, `iframe/src`, `form/action`, …). |
| `TAG_END_RE` | `re.Pattern` | A tag végének keresése a HTML5 tokenizer szerint (lásd `html2text()`). |
| `TAG_END_USE_RE` | `bool` | `True` CPythonban: a `html2text()` a `TAG_END_RE`-t használja. PyPy alatt `False`: ott ugyanez bájtonkénti ciklussal fut, mert a JIT-elt ciklus a gyorsabb. |
| `OPACITY_RE` | `re.Pattern` | Az `opacity:` értéke (szám, opcionálisan `%`) az `opacity_hidden()`-hez. |
| `MAXHEIGHT0_RE` | `re.Pattern` | Nulla értékű `max-height:` a `max_height_hidden()`-hez. |
| `FONTSIZE_RE`, `_FONTSIZE_PX` | `re.Pattern`, `dict` | A `font-size:` értéke és mértékegysége, ill. az egységek px-szorzói (`pt`, `pc`, `em`, `rem`, `%`) a `font_size_hidden()`-hez. |
| `ATTR_RE_CACHE` | `dict[str, re.Pattern]` | Az `html_extract_attr()` lefordított regex-cache-e. |
| `TAG_RE3`, `TAG_RE4`, `TAG_RE6` | `re.Pattern` | URL, e-mail cím és `.hu` domain felismerő regexek (`remove_url()`). `TAG_RE5` (számok) definiálva, de nincs használva. |
| `STAG_SA` | `re.Pattern` | SpamAssassin `*****SPAM{15.0}*****` jellegű tárgy-tag. |
| `VOCAB_SPLIT_RE` | `re.Pattern` | A `vocab_split()` szó-tokenje: `isalnum` karakterek, ASCII számjegy után a `: - / .` is. |
| `hdr_re` | `re.Pattern` | RFC 2047 encoded-word (`=?charset?Q|B?...?=`) felismerése. |
| `MBOX_HDR_RE` | `re.Pattern` | Fejlécsor eleje (`Név:`) a `readfolder()` levélhatár-felismeréséhez. |
| `PART_HDR_RE` | `re.Pattern` | Fejlécsor eleje (`Név:`, a kettőspont előtt szóköz is lehet) a fejléc nélküli MIME részek felismeréséhez; lásd `parse_eml()`. |
| `PART_HDRS_RE`, `HDR_LINE_RE` | `re.Pattern` | Összefüggő fejlécsorok a folytatósoraikkal, és egy fejlécnek látszó sor: hol ér véget a rész fejléce, ha nincs utána üres sor; lásd `parse_eml()`. |
| `GUESS_BO_RE` | `re.Pattern` | A törzs első olyan `--xxx` sora, amelyet rögtön `Content-` kezdetű sor követ: a hiányzó vagy hibás boundary kitalálásához; lásd `parse_eml()`. |
| `CT_LINE_RE` | `re.Pattern` | `Content-Type:` kezdetű sor bárhol: a kettévágott fejléchez és a hiányzó `Content-Type`-hoz; lásd `parse_eml()`. |
| `NOT_B64_TEXT_RE` | `re.Pattern` | Base64-ben nem előforduló karakter: a tévesen base64-nek jelölt szöveges részekhez; lásd `parse_eml()`. |
| `B64_CHAR_RE`, `NOT_B64_CHAR_RE` | `re.Pattern` | Egy base64 karakter, illetve minden más: a hibás lezárású base64 dekódolásához; lásd `decode_body()`. |
| `B64_START_RE`, `B64_BREAK_RE`, `NOT_B64_RE`, `NOT_HEX_RE`, `NOT_TEXT_RE`, `RAW_MAIL_RE` | `re.Pattern` | A jelöletlen base64 felismerése az `undo_transfer()`-ben; a `RAW_MAIL_RE` a beágyazott nyers levelet jelzi a QP-felismerésnek. |
| `QP_SCAN_RE`, `QP_3D_RE`, `QP_HI_RE`, `QP_RUN_RE`, `QP_HIW_RE`, `QP_URLPRE_RE`, `QP_BAD_RE`, `QP_SEL_RE` | `re.Pattern` | A be nem jelentett QP felismerése (`qp_detect()`) és szelektív feloldása (`qp_decode()`). A `QP_SCAN_RE` egy menetben megszámolja a jelnek számító kódokat; a legtöbb részben nincs találat, és ott ennyi a teljes költség. |
| `PDF_RE`, `RTF_RE`, `PDF_B64_RE`, `RTF_B64_RE` | `re.Pattern` | A PDF (`%PDF-1`) és az RTF (`{\rtf`) kezdete, nyersen és base64-ben; lásd `fix_type()`. |
| `QP_WIDE_RE` | `re.Pattern` | A hibás, 3 jegyű QP kód (`=151` → `ő`) nyoma a dekódolt szövegben: 0x10–0x17 vezérlőkód + hexa számjegy; lásd `text_payload()`. |
| `QP_ERR_RE`, `QP_CTL_RE` | `re.Pattern` | A QP-nek jelölt rész érvénytelen `=` jele, illetve vezérlőkarakter kódja, a hibapontokhoz; lásd `qp_errors()`. |
| `MIXED_MIN` | `int` | Ennyi karaktertől (500) válthatja le egy `multipart/mixed` későbbi sima szöveges tagja (vagy bárhol egy naptárrész) az eddigi szöveget; lásd `eml2str()`. |
| `ICS_PROP_RE` | `re.Pattern` | Egy iCalendar mező: név, paraméterek (idézőjelben kettőspont is lehet), érték; lásd `parse_ics()`. |
| `MAX_MIME_DEPTH` | `int` | A MIME-fa legnagyobb mélysége (10): ennél mélyebben a `parse_eml()` a multipart / message részeket nem bontja tovább. |
| `param_re` | `re.Pattern` | RFC 2231 paraméternév-utótag (`*`, `*N`, `*N*`) felismerése (`rfc2231_decode()`). |
| `from_re1`, `from_re2` | `re.Pattern` | `From:` fejléc formátumai: `"Név" <cím>` ill. `cím (Név)`. |

A modul betöltésekor regisztrálódik a **`"mixed"`** nevű codec hibakezelő (`codecs.register_error`),
így bármely `bytes.decode(..., "mixed")` hívás a hibás bájtokat nem dobja el, hanem latin1/cp1252
szerint (az `invalid_charrefs` táblával) karakterré alakítja; kivétel a CESU-8 / WTF-8 surrogate-pár (`cesu8_pair()`: egy
UTF-16 párként, 2×3 bájttal kódolt karakter, pl. emoji, amit a szigorú UTF-8 elutasít), azt egyben a valódi karakterré alakítja. Ugyanígy működik a **`"mixed_iso8859-2"`** és a
**`"mixed_cp1250"`** hibakezelő, csak ezeknél a felső fél (`A0–FF`) a latin2 ill. cp1250 szerint dekódolódik
(`_mixed_factory()`); a `safe_decode()` használja őket a latin2 / cp1250 jelölésű, de UTF-8-at is tartalmazó szövegekhez. A
**`"mixed_cp1251"`** ugyanez cp1251-gyel, de a `80–FF` tartományra (ott a `80–9F` is cirill betű), a `safe_decode()` `hint`
paraméteréhez (cp1251 MIME-kódlap, amit a HTML `<meta charset=utf-8>` felülírt), ha a bájtok cirill szövegnek látszanak
(`_cyrillic_like()`).

---

## Fő (magas szintű) függvények

### `eml2str(msg, ds2=False)`
A modul fő belépési pontja: nyers e-mailből kinyeri a "legjobb" szöveges törzset.

| Paraméter | Típus | Leírás |
|---|---|---|
| `msg` | `bytes` | A teljes nyers üzenet (fejléc + törzs). |
| `ds2` | `bool` | Ha `True`, a `Subject:` fejlécet is dekódolja (és eltávolítja belőle a spam-tageket). |

**Visszatérés:** `str` – a kinyert szöveg; vagy `ds2=True` és nem üres subject esetén
`tuple[str, str]` = `(subject, text)`.
> Ha `ds2=True`, de nincs (vagy üres) Subject, akkor is csak `str` jön vissza – ez szándékos,
> a deepspam2 így várja.

Több `Subject:` fejléc esetén az első nem üres (a spam-tagek eltávolítása után sem csak szóközből álló) számít: a levelezők
és a legtöbb parser is az elsőt mutatja, a szűrő is azt lássa, amit az olvasó. Ha mind üres, az utolsó marad.

Működés: `parse_eml(decode='lazy')`-val MIME-fát épít (legfeljebb `MAX_MIME_DEPTH` = 10 szint mélyen), bejárja a leveleket (leaf part-okat), és a
nem-csatolmány `text/*`, `application/ics`, TNEF és RTF részeket (a rosszul jelölt PDF / RTF típusát előbb a `fix_type()` javítja) `text_payload()`-dal (transfer-decoding, a jelöletlen base64 / QP is) és
`decode_payload()`-dal dekódolja. A többi rész (képek, zip, egyéb csatolmányok) base64 / QP dekódolása így el sem
készül, ami csatolmány-nehéz leveleknél jelentős gyorsulás; az eredmény ugyanaz, mint `decode=True`-val.
Az a csatolmány, amelyet csak a `fix_type()` ismert fel RTF-nek (pl. `.doc`), nem kerül a szövegbe: többnyire kártevő, és a csali szövege
kiszorítaná a levelet.
Heurisztika a választáshoz: a HTML / TNEF rész előnyt élvez (>20 karakter; de ha egyetlen betű vagy szám sincs benne, pl. csak `&nbsp;`
vagy kép, akkor nem írja felül a már meglévő szöveget), egy későbbi rész
felülírja az eddigit, ha legalább fele olyan hosszú, és a SpamAssassin riport ("Spam detection
software,…") mindig felülíródik. Ha találunk 200 karakternél hosszabb HTML/TNEF szöveget, leáll.

A `multipart/mixed` tagjai nem egymás változatai, mint az `alternative`-éi, ezért köztük szigorúbb a szabály (`mixed_siblings()`): a későbbi
tag csak akkor váltja le az eddigi szöveget, ha legalább 2x olyan hosszú, és sima szövegnél (nem HTML / TNEF) legalább `MIXED_MIN` = 500
karakter. Így a rövid üzenet utáni aláírás, levelezőlista-lábléc vagy reklám nem szorítja ki magát az üzenetet, de a „számla mellékelve”
típusú kísérőszöveg vagy egy üres első rész után álló valódi tartalom megmarad. Az 500-as határ a teljes korpuszból (171 ezer levél)
jön: a leghosszabb ilyen lábléc 453, a legrövidebb valódi későbbi szöveg 992 karakter volt.

- **HTML előnye:** sima szöveg után a HTML / TNEF tag itt is az általános szabály szerint nyer, akkor is, ha rövidebb: ez többnyire
  hibásan `mixed`-nek jelölt `alternative`, ahol a sima változat generált, gyakran hibás vagy URL-ekkel teli.
- **Többi multipart:** a szigorúbb szabály az `alternative` és a `report` kivételével mindre érvényes, mert ott is az első tag a levél.
  A `related`-ben utána a beágyazott képek és egyéb erőforrások jönnek (a `start=` paramétert, ami más tagot is kijelölhetne, nem nézi),
  a `signed`-ben a digitális aláírás, ami `application/*` típusú, tehát eleve nem kerül szóba. Az ismeretlen altípus a szabvány szerint `mixed`.
- **Naptár:** a `text/calendar` / `application/ics` rész bármelyik multipartban, az `alternative`-ben is, csak e szerint a szabály szerint (2x olyan
  hosszú és legalább 500 karakter) váltja le a meglévő szöveget. A naptár szövege többnyire a levél másolata, vagy csak az esemény címe, ami
  különben felülírná a rövid választ („Sajnos órám van”). Ha a levélnek nincs más szövege, a naptáré marad.
- **Csatolt levél (`message/*`):** az általános szabály él, mert hibaértesítésnél és SpamAssassin riportnál a csatolt eredeti levél a fontos.

**Törzs nélküli levél:** ha a bejárás végén nincs szöveg (nincs törzs, vagy üres, pl. csak egy kép), akkor az első olyan csatolt (`attachment`) `text/*`
rész adja, amelyikből kijön valami. Ilyen a csatolt `.txt`-ben, HTML-ben vagy naptárban küldött spam. Ha van bármilyen rövid törzs, a csatolmány nem
kerül szóba. A más típussal (pl. `application/octet-stream`) küldött `.htm` fájlt ilyenkor sem nézi.

### `mixed_siblings(a, b)`
Igaz, ha két levélrész egy mixed-szerű multipart külön tagjaiban van, vagyis nem ugyanannak a szövegnek a változatai (lásd `eml2str()`).

- `a`, `b`: `tuple` – a részek útvonala a MIME-fában, szintenként `(szülő típusa, sorszám, saját típus)`; `b` a későbbi rész.
- **Visszatérés:** `bool`

### `get_mimedata(eml, colors=None)`
Debug / megjelenítő célú MIME-fa kibontás (pl. GUI-s levélnézőhöz).

| Paraméter | Típus | Leírás |
|---|---|---|
| `eml` | `bytes` | Nyers üzenet. |
| `colors` | `dict[str, bytes]` | A `html2text(debug=True, colors=...)`-nek továbbadott jelölőkódok (lásd ott). |

**Visszatérés:** `tuple[list[str], list[bytes]]` = `(mimeinfo, mimedata)`
A két lista mindig egyforma hosszú, és index szerint összetartozik (`mimeinfo[i]` ↔ `mimedata[i]`).
Az első pár: `"RAW message: N bytes"` ↔ a teljes nyers levél. Utána MIME részenként:

| Feltétel | `mimeinfo` sor | `mimedata` blokk |
|---|---|---|
| ha nincs fájlnév | típussor: behúzás + típus + `[charset]` + `(nyers méret)` + payload méret | a dekódolt payload (vagy ha nincs, a nyers rész) |
| ha van fájlnév | típussor | a nyers rész (fejléccel együtt) |
| | `disposition: fájlnév` sor | a dekódolt payload (vagy a nyers rész) |
| ha van kinyert szöveg, és eltér a payloadtól | `Extracted text: <karakter>/<bájt>` | a kinyert szöveg UTF-8 bájtokként; HTML/XML résznél a felesleges szóközök nélkül, és az üres sorokból legfeljebb egy marad egymás után (a bekezdések tagolása megmarad, a 20–30 üres sor nem) |

A payload itt is a `text_payload()` eredménye: a jelöletlen base64 / QP szöveg dekódolva látszik, a rosszul jelölt PDF / RTF pedig a javított típussal.

HTML / XML résznél a payload blokk a `html2text(debug=True)` által "prettify"-olt, annotált HTML, a `colors` szerint jelölve, és a rész charsetje szerint UTF-8-ra átkódolva (`safe_decode`), hogy a néző ékezetesen mutassa; a sorok elején álló pozíciók a nyers bájtokra vonatkoznak.

### `parse_eml(data, debug=False, decode=False, level=0, p=0, pend=-1, errors=None)`
Saját, rekurzív MIME parser. A `data`-t nem másolja, csak pozíciókkal (`p`, `pend`) dolgozik.
A `base64` vagy `quoted-printable` kódolású `message/*` részeket nem bontja tovább: levélként (leaf part)
kezeli őket, a többi leaf részhez hasonló payload-kezeléssel. Az `eml2str()` ezeket a nem szöveges részeket kihagyja.

| Paraméter | Típus | Leírás |
|---|---|---|
| `data` | `bytes` | A teljes nyers üzenet. |
| `debug` | `bool` | Részletes kiírás stdout-ra: a feldolgozás lépései és a hibás levelek rendellenességei. |
| `decode` | `bool \| str` | Ha `True`, a leaf részeknél a transfer-encodingot (base64/QP) is dekódolja → `"payload"` kulcs. Ha `'lazy'`, csak megjegyzi a törzs helyét (`"_body"` kulcs), és a dekódolás a `get_payload()` hívásakor történik. |
| `level` | `int` | Rekurziós mélység (belső használatra). `MAX_MIME_DEPTH` (10) felett a multipart / message részeket már nem bontja tovább: egyszerű (nem szöveges) részként kezeli őket. |
| `p`, `pend` | `int` | Az aktuális rész kezdő/záró pozíciója `data`-ban (`pend=-1` → `len(data)`). |
| `errors` | `list` | A közös hibalista (belső használatra), lásd `_mime_errors`. |

**Visszatérés:** `dict` az alábbi kulcsokkal:

| Kulcs | Típus | Tartalom |
|---|---|---|
| `headers` | `list[bytes]` | Összefűzött (unfolded) fejlécsorok. |
| `raw` | `tuple[int, int]` | A rész `(start, end)` pozíciója a `data`-ban. |
| `size` | `int` | A rész teljes mérete. |
| `hsize` | `int` | A fejléc mérete (az üres sorral együtt). |
| `ct` | `dict[bytes, bytes]` | `parse_ctyp()` eredménye: `b'_ct'`, `b'_cd'`, `b'_ce'` + paraméterek (`b'charset'`, `b'boundary'`, `b'name'`, `b'filename'`…). |
| `ctyp` | `str` | Content-Type kisbetűvel, alapértelmezés `'text/plain'`; ha a típus hiányzik, de a törzs boundary-kkel tagolt, `'multipart/mixed'` (lásd lent). |
| `charset` | `str \| None` | Charset kisbetűvel. |
| `encoding` | `str` | Content-Transfer-Encoding kisbetűvel (lehet `''`). A hibás `base-64` név `base64` lesz, több ilyen fejlécnél pedig lásd lent. |
| `disp` | `str \| None` | Content-Disposition (`attachment`, `inline`…). |
| `name` | `str \| None` | Dekódolt fájlnév (`filename`, ennek hiányában `name`, mindkettő `ct_param()`-mal, tehát RFC 2231 és RFC 2047 szerint is); dekódolási hibánál `"EXC!"`. |
| `parts` | `list[dict]` | Alrészek (`multipart/*` és `message/*` esetén), ugyanilyen szerkezettel. |
| `payload` | `bytes` | Csak `decode=True` és leaf rész esetén: a transfer-decoded törzs. `decode='lazy'` esetén az első `get_payload()` hívás tölti ki. |
| `_body` | `tuple[bytes, int, int]` | Csak `decode='lazy'` és leaf rész esetén: `(data, start, end)`, a még nem dekódolt törzs helye. |
| `_mime_errors` | `list[tuple[int, str]]` | Csak a gyökérelemben: a levél MIME hibái `(pontszám, indoklás)` párokként, lásd lent. Hibátlan levélnél üres lista. |

Toleráns a hibás levelekkel szemben (hiányzó záró boundary, boundary előtti fejlécek, CRLF/LF
keverés stb.); a rendellenességeket csendben kezeli, csak `debug=True` esetén jelzi `print()`-tel
(`BoundaryNotFound:`, `BoundaryNoNewline:`, `BoundaryFixCont:`, `BoundarySkip:`, `PreBoundaryText:`, `PostBoundaryText:`,
`BoundaryGuessed:`, `FilenameExc:`).
A modul `debug` nélkül semmit nem ír stdoutra: a `debug` paraméter nélküli függvények (`decode_body()`, `hdrdecode4()`,
`readfolder()`) fejlesztéskori kiírásai ki vannak kommentezve a kódban.
A fejléc végét a `header_end()` keresi.

A záró boundary utáni szövegből (epilógus) is rész lesz, ha 2 karakternél hosszabb. Kivétel a kóbor második zárósor:
ha a záró boundary után egyetlen, `--` kezdetű, szóköz nélküli sor áll (jellemzően a boundary csonkolt nevével, `--xxx--`
alakban), az kimarad, mert rövid levélnél ez váltaná le a valódi szöveget.

Ha egy alrész (`level>0`) fejléc és üres sor nélkül, rögtön szöveggel kezdődik, vagyis az első üres sorig egyetlen sora sem fejléc (`PART_HDR_RE`),
akkor az egész rész a törzs: `headers` üres, `hsize` 0. Ha legalább egy sor fejlécnek látszik (akár a szövegben egy `Figyelem: …`), marad a szokásos
feldolgozás, így a sérült első sorú, de valódi fejléc (`:essage-ID: …`) nem kerül a szövegbe.

**Hiányzó vagy hibás boundary:** ha egy `multipart/*` résznek nincs `boundary` paramétere, vagy a megadott boundary sehol nem fordul elő a törzsben
(más, csak kis- és nagybetűben tér el, vagy a törzsben toldalék van rajta), akkor a törzs első olyan `--xxx` sora lesz az, amelyet rögtön `Content-` kezdetű
sor követ (`GUESS_BO_RE`). A `ct[b'boundary']` ilyenkor is a fejlécben megadott érték marad. Ha nincs ilyen sor, minden marad a régiben. Helyes levélnél a
keresés nem fut le. A `text/plain`-nek jelölt szövegbe másolt vagy idézett nyers levelet nem bontja ki.

**Nincs `Content-Type`, de a törzs boundary-kkel tagolt:** ha a törzsben van `GUESS_BO_RE`-nek megfelelő sor, a rész `multipart/mixed` lesz, különben az
egész levél (a base64 csatolmányokkal együtt) szövegnek számítana, és a csatolmány rejtve maradna. A `ct`-ben ilyenkor sincs `b'_ct'` és `b'boundary'`.
Kivétel, ha a törzsben már az első boundary előtt is van `Content-Type:` sor (`CT_LINE_RE`): az szövegként idézett levél (pl. visszapattanó), az marad szöveg.

**Üres sorral kettévágott fejléc:** ha a fejlécben nincs `Content-Type`, de a következő bekezdésben (a következő üres sorig, vagy az első `--` kezdetű
sorig) van, akkor az a bekezdés is a fejléchez tartozik. A levélre és az alrészekre is érvényes. Ha a fejlécben már van `Content-Type`, az üres sor
utáni fejlécsorok a szövegbe kerülnek.

**Nincs üres sor az alrész fejléce után:** a törzs ott kezdődik, ahol a fejlécsorok és folytatósoraik elfogynak (`PART_HDRS_RE`), különben a szöveg az
első üres sorig, vagy ha nincs ilyen, az egész rész fejlécnek számítana, és elveszne. Ha van később üres sor (már a szövegben), akkor csak abban az
esetben vág, ha addig nem jön több fejlécnek látszó sor (`HDR_LINE_RE`). Erre azért van szükség, mert gyakori a behúzás nélküli, külön sorba tört
`charset="..."`, ami után még jön a `Content-Transfer-Encoding`. Emiatt viszont egy `Figyelem: …` kezdetű sort tartalmazó első bekezdés továbbra is elvész.

**Content-Transfer-Encoding:**
- Több ilyen fejléc közül az utolsó számít, kivéve, ha bármelyik `base64`: akkor az nyer, hogy a csatolmány ne vesszen el.
- Ha egy `text/*` rész `base64`-nek van jelölve, de az első 200 bájtjában base64-ben nem előforduló karakter van (`<`, pont, zárójel…), akkor sima
  szöveg: az `encoding` üres lesz, és a törzs nyersen marad. Ez csak a fájlnév (`name`, `filename`) és `Content-Disposition: attachment` nélküli
  részekre érvényes. A base64 dekóder átugorja az idegen karaktereket, ezért egy `text/plain; name="a.zip"` csatolmányt az adat elé tett egyetlen
  ponttal el lehetne rejteni a vírusszűrő elől.

### MIME hibák (`_mime_errors`)
Az RFC-vel ellentétes, de többnyire javítható hibák listája, `(pontszám, indoklás)` párokkal. A `pymavis-ng` a pontokat összeadhatja, az indoklást
naplózhatja. A feldolgozást nem befolyásolja, az `eml2str()` nem használja. Ugyanaz a hiba egy levélben csak egyszer kerül be (`mime_error()`), hogy
egy sok részes, de javítható levél ne gyűjtsön össze sok pontot.

| Pont | Indoklás | Mikor |
|---|---|---|
| 3 | `wrong boundary in the header` | a megadott boundary nincs a törzsben, de van helyette más |
| 3 | `multipart without boundary parameter` | nincs `boundary` paraméter, a törzsből derül ki |
| 3 | `boundary not found` | multipart, de a törzsben nincs használható boundary |
| 3 | `header before the first boundary` | `Content-Type` sor az első érvényes boundary előtt: az első rész boundary sora hibás vagy hiányzik |
| 3 | `no content-type, but found a boundary` | nincs `Content-Type`, de a törzs boundary-kkel tagolt |
| 3 | `too deep MIME structure` | `MAX_MIME_DEPTH`-nél mélyebb |
| 3 | `base64: data after the padding` | a lezáró `=` után is van adat |
| 2 | `base64: extra character at the end` | egyetlen fölös karakter a base64 végén |
| 2 | `plain text marked as base64` | `base64`-nek jelölt, de sima szöveg |
| 2 | `unknown transfer-encoding: …` | nem szabványos kódolásnév (`CTE_OK`), pl. `base-64` |
| 2 | `content-transfer-encoding redefined` | kétszer szerepel egy részben |
| 2 | `quoted-printable: invalid code` | QP-nek jelölt, de az `=` után nem nagybetűs hexa kód vagy sorvég áll (pl. nyers HTML), vagy szövegben vezérlőkarakter kódja van (pl. a 3 jegyű `=151`) |
| 1 | `content-type redefined`, `content-disposition redefined` | kétszer szerepel egy részben |
| 1 | `header line too long` | 8192 bájtnál hosszabb fejléc (a sok címzettes `To:` és `Cc:` kivételével) |
| 1 | `MIME part without header` | az alrész rögtön szöveggel kezdődik |
| 1 | `no closing boundary` | hiányzik a záró boundary |
| 1 | `header is split by an empty line` | üres sorral kettévágott fejléc |
| 1 | `no empty line after the part header` | nincs üres sor az alrész fejléce után |
| 1 | `quoted-printable: 8 bit character` | QP-nek jelölt, de nyers 8 bites bájt is van benne |
| 1 | `quoted-printable text without declaration` | QP-kódolt szöveg jelölés nélkül (`qp_detect()`); névvel ellátott vagy csatolt résznél nem számít |

- A két `base64:` és a három `quoted-printable` hiba csak a dekódoláskor derül ki, ezért `decode='lazy'` esetén nem kerül a listába.
- A QP-nek jelölt rész hibáit idézett szöveg nem válthatja ki, mert a kódoló az idézett `=` jelet is kódolja. A jelöletlen QP-t egy tört levelet idéző
  válasz is kiválthatja, ezért csak 1 pont. Nem hiba a duplán kódolt QP (ez is lehet idézet) és a 76 karakternél hosszabb QP-sor (a dekódolást nem befolyásolja).
- A szövegben idézett, továbbküldött vagy tört fejlécsorok nem adnak pontot, mert a szöveges részek tartalmát a `parse_eml()` nem értelmezi. Kivétel,
  ha magának a levélnek nincs `Content-Type` fejléce, és a szövege fejlécsorokkal kezdődik (1 pont), vagy boundary-kkel tagolt (3 pont).

### `qp_errors(body, encoding, eml, errors)`
A quoted-printable hibáit teszi az `errors` listába (lásd a táblázatot). A `parse_eml()` hívja minden dekódolt részre `decode=True` esetén.

- `body`: `bytes` – a rész törzse dekódolás előtt
- `encoding`: `str` – a megadott kódolás
- `eml`: `dict` – a rész (`ctyp`, `disp`, `name`)
- `errors`: `list` – a közös hibalista
- **Visszatérés:** nincs.

### `get_payload(eml)`
A `parse_eml(decode='lazy')` által adott rész transfer-decoded törzse.

- `eml`: `dict` (egy `parse_eml()` rész)
- **Visszatérés:** `bytes | None` – ha még nincs `"payload"`, de van `"_body"`, dekódolja (`decode_body()`) és el is
  tárolja; `decode=True`-val épített részeknél a meglévő `"payload"`-ot adja.

### `fix_type(eml)`
A rész `"ctyp"` mezőjét a tartalom eleje alapján `application/pdf`-re vagy `application/rtf`-re javítja, ha az biztosan PDF vagy RTF.
Minden más típust békén hagy (pl. a csatolt forráskód az marad, aminek jelölték).

- `eml`: `dict` (egy `parse_eml()` rész)
- **Visszatérés:** nincs, a rész dictjét módosítja.

Az `eml2str()` minden részre meghívja. `decode='lazy'` esetén sem dekódol: base64-nél a PDF / RTF kezdetének base64 alakját keresi.

### `text_payload(eml)`
Mint a `get_payload()`, de a `text/*` részeknél a jelöletlen vagy hibásan jelölt base64 / QP kódolást is feloldja (`undo_transfer()`, a rész típusát is átadva).

- `eml`: `dict` (egy `parse_eml()` rész)
- **Visszatérés:** `bytes | None` – `None` akkor is, ha a szövegnek jelölt rész jelöletlen base64-ként kódolt bináris adat (pl. kép); a dekódolt
  adat ilyenkor is a `"payload"`-ba kerül, a típus nem változik. Binárisnak az számít, amibe a feloldás hozott vezérlőkaraktert: ami már a nyers
  szövegben is ott volt, az nem (a QP-feloldás ilyet nem hoz be, és egy elszórt vezérlőkarakter miatt a rész nem veszhet el).

A típust is javítja (`fix_type()`), a feloldott kódolás után is. A PDF-et az `eml2str()` nem teszi a szövegbe, de a dekódolt `"payload"` később egy
PDF-feldolgozónak átadható.

A `quoted-printable` kódolású szövegben a hibás, 3 jegyű kódokat is javítja: egyes spammerek a 255 feletti Unicode kódot is `%02X`-szel írják ki, így az
`ő` (`U+0151`) `=151` lesz, amit a QP dekóder `\x15` + `1`-nek olvas. A 0x10–0x17 vezérlőkód + hexa számjegy párokból ezért a megfelelő
(`U+0100`–`U+017F`) betű lesz, UTF-8-ban. A `decode_body()` ezt nem teheti meg, mert nem ismeri a típust, és a bináris csatolmányokat is átírná.

### `header_end(data, p, pend)`
A fejléc vége a `data[p:pend]`-ben, egyetlen menetben (a sorvégeken lépkedve).
Üres fejlécszakasznál a kezdő LF vagy CRLF után (`p+1`, illetve `p+2`); egyébként az első
`\n\n` vagy `\r\n\r\n` után. Ha nincs üres sor: `pend`. A visszaadott pozíció abszolút, nem `p`-hez viszonyított.

- **Visszatérés:** `tuple[int, bytes]` = `(hsize, newline)`, ahol `newline` `b'\n'` vagy `b'\r\n'`.

> A korábbi két külön `find()` CRLF-es levélnél (ahol nincs `\n\n`) minden MIME-résznél a rész végéig keresett.

### `readfolder(f, do_eml, keephdrs=['from','subject','x-deepspam','x-grey-ng'], getraw=False)`
mbox formátumú (`From ` sorokkal elválasztott) postafiók-fájl gyors végigolvasása, teljes parse nélkül.

| Paraméter | Típus | Leírás |
|---|---|---|
| `f` | bináris fájlobjektum | Valódi (lemezen lévő) fájl, pl. `open(path, 'rb')`; a `f.tell()`-től kezdi. |
| `do_eml` | `Callable[[dict, bytes \| int], Any]` | Callback, levelenként hívódik: `do_eml(eml, raw)`, ahol `raw` a teljes nyers levél (a `From ` sorral együtt), ha `getraw=True`, különben a levél mérete bájtban. |
| `keephdrs` | `list[str]` | Mely fejléceket (kisbetűs névvel) tegye bele a dict-be. |
| `getraw` | `bool` | Ha `True`, a callback a nyers levelet kapja (`bytes`), különben a méretét (`int`). |

A callbacknek átadott `eml` dict kulcsai: `_fpos` (a levél kezdete), `_from` (a `From ` elválasztó
sor), `_hsize` (fejlécméret, ha volt a fejléc után üres sor), `_attach` (`True`, ha van `Content-Disposition: attachment` sor a törzsben), valamint
a `keephdrs` szerinti fejlécek nyers (nem RFC2047-dekódolt) `str` értékkel.

Ha a callback kifejezetten `False`-t ad vissza, az olvasás az adott levél után megáll.
`None` (például `return` nélküli callback) és `True` esetén folytatódik; csak a konkrét
`False` érték állítja meg, más falsy érték, például `0`, nem.

**Visszatérés:** `int` – a következő levél kezdőpozíciója, vagy teljes beolvasásnál az indításkori
fájlméret; a fájlpozíciót is ide állítja. A következő hívás innen folytatja. Így a callbackkel
darabszámra is korlátozható az olvasás, kivétel vagy `sys.exit()` nélkül.

Működés: `mmap`-pel képezi le a fájlt (csak a ténylegesen olvasott lapok töltődnek be), a leveleket `find()`-dal vágja
szét, és soronként csak a fejléceket dolgozza fel (a törzset nem járja be). Új levél ott kezdődik, ahol a `From ` sor után fejléc jön
(`MBOX_HDR_RE`): a szöveg `From `-mal kezdődő sora („From Seville, …”) így nem vágja ketté a levelet. A fájl végén álló `From ` sor
határnak számít, mert az egy éppen íródó új levél eleje lehet. Megkötések:
- az indításkori fájlméretig olvas; ami közben hozzáíródik, azt a következő hívás látja;
- a fájlt futás közben nem szabad csonkolni (a leképezett, de megszűnt rész olvasása SIGBUS-t okoz);
- pipe, `stdin`, `gzip.open()` stb. nem használható (nem leképezhető).

---

## Dekódolás / tartalomkonverzió

### `decode_payload(data, ctyp="text/html", charset=None)`
Egy (már transfer-decoded) MIME rész bájtjait alakítja végleges, tiszta Unicode szöveggé.

| Paraméter | Típus | Leírás |
|---|---|---|
| `data` | `bytes` | A rész payloadja. |
| `ctyp` | `str` | Content-Type. |
| `charset` | `str \| None` | Deklarált karakterkészlet. |

**Visszatérés:** `str`

Lépések:
0. BOM esetén az dönti el a kódlapot (`BOMS`), a BOM-ot levágja.
1. Típus szerinti előfeldolgozás: `text/calendar`/`application/ics` → `parse_ics()`; DOCX → `parse_docx()`;
   TNEF → `parse_tnef_body()` (a HTML body-t a `tnef_mini` már `str`-ként adja, ezt UTF-8-ra kódolva → `html2text()`, charset `utf-8`; különben az RTF body a `parse_rtfhead()` szerinti
   kódlappal → `rtf_to_text_safe()`; ha ez hibázik, a nyers TNEF adat marad; ha nincs benne törzs, csak melléklet, vagy sérült, az eredmény üres, így nem szorítja ki a levél szövegét);
   HTML (vagy HTML-nek *látszó* text/plain) → charset felülírás a `<head>`-ből (`parse_htmlhead()`, BOM esetén nem),
   nem ASCII-kompatibilis kódlapnál (`ascii_compatible()`: iso-2022-*, utf-16/32, utf-7, hz) előzetes dekódolás
   UTF-8-ra (`safe_decode()`, `mixed` hibakezelővel, hogy a kósza 8 bites bájtok megmaradjanak), majd `html2text()`.
2. Charset feloldás: alapértelmezés `iso8859-1`, felülírások a `charset_name()` szerint (az aliasokat a codec-kereső kezeli).
   `application/rtf` és `text/rtf` esetén az RTF saját `\ansicpg`-je elsőbbséget kap (`parse_rtfhead()`).
3. Dekódolás: ASCII-kompatibilis kódlapnál előbb szigorú UTF-8 (gyakran UTF-8 a más charsettel jelölt szöveg),
   ha ez nem sikerül, vagy a kódlap nem ASCII-kompatibilis: `safe_decode()` (a deklarált kódlap `"mixed"`
   hibakezelővel; latin1/2-nél UTF-8 + `mixed_*`, ha UTF-8 ékezetek vannak benne; ismeretlen codec: UTF-8 `"mixed"`).
4. RTF esetén `rtf_to_text_safe()` (a `\'xx` escape-ek kódlapja `rtf_hex_encoding()` szerint), egyébként HTML
   entitások feloldása (`html.unescape`).
5. Végül minden karakter átfut az `invalid_charrefs` táblán (`fix_chars()`).

> A `tnef_support` flaget itt nem ellenőrzi, ez a hívó (`eml2str()`, `get_mimedata()`) feladata.
> Az RTF konverzió striprtf nélkül is működik (`rtf_fallback_text()`), ezért az RTF részeket a hívók
> `rtf_support` nélkül is feldolgozzák.

### `decode_body(data, encoding, binary=True, errors=None)`
Content-Transfer-Encoding dekódolás.

| Paraméter | Típus | Leírás |
|---|---|---|
| `data` | `bytes` | Kódolt törzs. |
| `encoding` | `str` | `base64`, `quoted-printable`, `7bit`/`8bit`/`binary`. Minden más (a hibás `utf-8` / `utf8` is) változatlanul marad; ha ilyen rész mégis QP, azt a `text_payload()` a tartalomból ismeri fel. |
| `errors` | `list \| None` | Ha meg van adva, a base64 hibák ebbe a listába kerülnek, lásd `_mime_errors`. |
| `binary` | `bool` | Csak QP-nél számít: ha `True` (alapértelmezés), dekódolás előtt minden sorvéget egységesen CRLF-re alakít (a csupasz LF-et is), így a dekódolt adatban is CRLF sorvégek lesznek. `False` esetén a sorvégek változatlanok. |

**Visszatérés:** `bytes` – dekódolt adat; hiba vagy ismeretlen kódolás esetén az eredeti `data`.

A base64-et a `decode_b64(data, errors=None)` dekódolja. Az idegen karaktereket átugorja, a hiányzó lezárást pótolja, és két hibát kezel:
- **A lezárás (`=`) után is van adat:** a `=` jeleket kihagyja, és az egészet egyben dekódolja, ahogy az Outlook. (A Python itt verziótól függően
  abbahagyná, vagy hibát dobna; a Thunderbird darabonként dekódol, a csak abban olvasható adatot nem bontja ki.) Két külön lezárt darabnál
  emiatt csak az első olvasható biztosan.
- **A végén egyetlen fölös karakter marad:** az nem ad ki bájtot, kimarad. Korábban ilyenkor a teljes adat dekódolatlanul maradt.

### `undo_transfer(data, ctyp='text/plain')`
Hiányzó, hibás vagy többszörös Content-Transfer-Encoding: magából a szövegből ismeri fel a base64 / QP kódolást, és feloldja
(legfeljebb 3 egymásba ágyazott szintig).

- `data`: `bytes` – a (`decode_body()` által már dekódolt) szöveges törzs
- `ctyp`: `str` – a rész típusa; naptárrészben (`text/calendar`, `application/ics`) QP-t nem keres
- **Visszatérés:** `bytes` – a dekódolt szöveg, vagy változatlanul (ugyanaz az objektum) a `data`, ha nem biztosan kódolt

A base64-et csak akkor oldja fel, ha a **teljes** szöveg kódolt; a szövegbe másolt tanúsítvány, kulcs érintetlen marad:
- **base64:** a szerkezet dönt: az első szó legalább 24 karakter, az egész csak base64 karakterekből és whitespace-ből áll. Ha több sorból
  áll, és a sorok (az utolsó kivételével) egyforma, legalább 40 karakter hosszúak, mindig dekódolja; az eredmény bináris is lehet. Egyetlen sornál,
  egyenetlen vagy rövid soroknál és csak hexa számjegyeknél (kód, hash, kulcs is lehet) csak akkor, ha szöveg jön ki belőle: érvényes UTF-8,
  vagy legalább 3/4 része ASCII. A PDF mindig dekódolódik. A régi sendmail `!` + sorvég + szóköz sortördelését kiveszi.
- **Szöveg vagy bináris:** a dekódolt szövegben a 32 alatti kódok közül csak TAB, LF és CR lehet (a végéről a NUL bájtok lekerülnek), különben
  bináris. Ez csak az itt felismert kódolás eredményére vonatkozik: a rendesen jelölt szövegekben előfordul elszórt vezérlőkarakter.
- **QP:** a `qp_detect()` dönt, a `qp_decode()` oldja fel; itt a szöveg kevert is lehet (QP-kódolt törzs nyers HTML keretben).

### `qp_detect(data, ctyp='text/plain')`
Be nem jelentett (vagy duplán alkalmazott) quoted-printable felismerése a tartalomból.

- **Visszatérés:** `bool`

Abból indul ki, amit egy QP-kódoló garantál: a kimenet 7 bites; az `=` jel csak `=XX` (nagybetűs hexa) vagy sorvégi lágy sortörés; a szöveg
saját `=` jeléből `=3D` lesz; betűt és számot nem kódol; vezérlőkaraktert (TAB, CR, LF kivételével) nem ír. A valódi levelekben a be nem
jelentett QP többnyire kevert (QP-kódolt törzs nyers `="` attribútumok, nyers URL-ek, 8 bites bájtok között), ezért két út van:
- **Erős jel**, ami véletlenül nem áll elő: legalább 3 `=3D`, vagy legalább 3 érvényes több bájtos UTF-8 kódsor (`=C3=A9`), vagy legalább
  3 szóbelseji ékezetes kód (`cser=E9p`), ha az `=` jelek legalább 2%-a ilyen. Ekkor kevert tartalom is QP, kivéve ha a szövegben nyers
  levélfejléc van (`=?utf-8?Q?…`, `Received:`, `Return-Path:` sor, pl. visszapattanó levélben). URL-paraméter értéke előtt egyik sem
  számít: a nyers `&midSig=3Dab…` értéke is kezdődhet így.
- **Gyenge jel:** legalább 2 lágy sortörés, ami után van folytatósor, vagy legalább 3 `=80`…`=FF` kód, ami nem URL-paraméter értéke.
  Ekkor csak a szabályos rész QP: 7 bites, minden `=` jel érvényes, és egyik kód sem vezérlőkarakter.

A naptárrész kimarad: ott a QP a tulajdonságok saját kódolása, és tele van `PARTSTAT=ACCEPTED` alakú véletlen egyezéssel. A döntések a
`QP_samples.mbox` részein ellenőrizhetők újra (`tests/qp_detect.py`, néhány másodperc); ott van a detektor könnyebben olvasható
referencia-változata is, a kettőnek egyeznie kell.

A `qp_count(data, rex, off=0, stop=0)` segédfüggvény egy minta találatait számolja azok nélkül, amik URL-paraméter értéke előtt állnak
(`QP_URLPRE_RE`, legfeljebb 64 karakteres paraméternév).

### `qp_decode(data)`
Szelektív QP-feloldás: csak azt a kódot oldja fel, ami QP-kódolótól származhat, így a kevert részek nyers darabjaihoz nem nyúl
(ezért nem `a2b_qp`).

- **Visszatérés:** `bytes`

Érintetlen marad: a vezérlőkarakterre dekódolódó kód (`width=100`), ami betű vagy szám lenne (`height=30`), az URL-paraméter értékének
eleje (`?id=95…`, kivéve a `=3D`-t), a kisbetűs hexa (`width=device-width`) és az érvénytelen `=` jel (`="…"`). A sorvégi `=` lágy
sortörés, kivéve a `==` után. Vezérlőkaraktert így sosem hoz be.

### `html2text(data, debug=False, colors=None)`
Saját, gyors, toleráns HTML → szöveg konverter (bájt szinten dolgozik, a karakterkódolás ekkor még nincs feloldva).

| Paraméter | Típus | Leírás |
|---|---|---|
| `data` | `bytes` | HTML forrás. |
| `debug` | `bool` | Ha `True`, egy tagenként tördelt, behúzott, pozíciókkal és warningokkal annotált HTML listát is visszaad. A 64 karakternél hosszabb beágyazott base64 adatot (`data:…;base64,…` URI-k, pl. képek) `base64,{N bytes base64 data}` alakra rövidíti (`DEBUG_B64_RE`); a kinyert szöveget ez nem érinti. |
| `colors` | `dict[str, bytes]` | Csak `debug=True` esetén: a debug HTML részeinek jelölése a megjelenítő saját kódjaival (pl. ANSI escape a `less -R`-hez). Kulcsok: bármelyik tagnév (`script`, `style`, `img`, …: annak a nyitó/záró tagje, a kihagyott blokkoknál – `script`, `style`, `title`, `svg`, `annotation` – a tartalma is), és a saját, `_` kezdetű kulcsok: `_comment` (`<!-- -->`), `_tag` (a nem nevesített tagok), `_text` (a tagok közti, a kinyert szövegbe kerülő szöveg), `_hidden` (a rejtettnek ítélt, a szövegből kimaradó rész: a `display:none` / `visibility:hidden` elemek teljes tartalma, `font-size` ≤ 2px, `max-height:0`, `mso-hide:all`, `opacity` < 0.5; a preview-header és a `signedadaptivecard` adat is), `_warn` (a `<!> \|` sorok), `_reset` (minden jelölt darab után, és `colors` megadásakor a kimenet elején is). Hiányzó kulcs: az a rész jelöletlen marad. A `debug=False` utat nem érinti. |

**Visszatérés:**
- `debug=False`: `bytes` – a szöveg.
- `debug=True`: `tuple[bytes, list[bytes]]` = `(text, html_lines)`.
- Ha a bemenetben nincs felismerhető tagkezdet: változatlanul adja vissza (`debug` esetén `(data, [data])`).

Jellemzők:
- Az első tag keresésekor is csak a `/`, `!`, `?` vagy ASCII betű által követett `<` számít tagkezdetnek;
  például a `2 < 3` összehasonlítás szövegként megmarad.
- A tag vége a HTML5 tokenizer szerint (`TAG_END_RE`, PyPy alatt és `debug` módban ugyanez bájtonként):
  - whitespace: tab, LF, FF, CR, szóköz;
  - a tag neve és az attribútumok neve whitespace-ig, `/`-ig vagy `>`-ig tart, a bennük lévő `=` és idézőjel nem
    nyit semmit (pl. `<id="x>` az első `>`-nél zár);
  - az attribútum neve után (whitespace után is) `=`, majd whitespace után az érték: `"idézett"`, `'idézett'` vagy
    idézőjel nélküli; ez utóbbi whitespace-ig vagy `>`-ig tart, a benne lévő `=` és idézőjel sem nyit semmit
    (`a=b=">"` és `a=="x>y"` az első `>`-nél zár);
  - lezáratlan idézet vagy `>` hiánya: a data végéig;
  - `<!...>`, `<?...>` és `</` + nem betű (bogus comment): mindig az első `>`-ig, idézőjelektől függetlenül.

  Így a tag sehol sem tart tovább, mint a böngészőkben: a szűrő elől nem rejtünk el olyan szöveget, amit a levél
  olvasója lát. `debug` módban a hibás helyen álló idézőjelekre warning íródik.
- `<style>`, `<script>`, `<title>`, `<svg>`, `<annotation>` blokkok és HTML kommentek kihagyása, CDATA kezelése.
  Lezáratlan komment (`<!--` után nincs `-->`): az első `>`-ig tart.
- Rejtett szöveg felismerése a `style`-t tartalmazó nyitó tagokban (a vizsgálat előtt a tagból minden whitespace törlődik,
  így a `display : none`, `display:\tnone` és a sortöréssel szétvágott – pl. a Postfix 990 karakteres tördelése miatt
  `font-s\n ize:1px` – stílus is felismerődik):
  - `display:none`, `visibility:hidden` (a `backface-visibility:hidden` nem): az elem **teljes tartalma** kimarad, a benne lévő tagekkel együtt.
    DOM-fa nélkül működik: egy lista (`hs`) csak a rejtett elemen belül követi a nyitott tageket. A rejtett rész vége: a rejtett elem
    záró tagje; egy kívül nyitott elem záró tagje (pl. lezáratlan `<div>` a cellában: `</td>`; blokk-elemet a soron belüli tagek
    zárója és a `</p>` nem zár le); vagy egy nyitó tag, ami implicit lezárja (`HIDE_ENDERS`). Lezáratlan elemnél a data végéig tart, mint a
    böngészőkben. Kétes esetben inkább láthatónak veszi a szöveget. A rejtett `<table>` / `<tbody>` / `<tr>` cellán kívüli
    szövege látható marad, mert a böngésző kiemeli a táblázatból. A lista legfeljebb 200 elemű (rosszindulatúan mély egymásba ágyazás ellen).
  - `font-size` legfeljebb 2 px (`font_size_hidden()`: az utolsó érték, px-re váltva; egység nélkül csak a `0`), `max-height:0` (`max_height_hidden()`),
    `mso-hide:all`, `opacity` 0.5 alatt (`opacity_hidden()`): csak a tag utáni szöveg marad ki, a következő tagig (a betűméretet a belső
    elem felülírhatja, a többit óvatosságból nem örökíti).
  - Void elemek (`br`, `img`, `hr`, `input`…), kommentek és záró tagek stílusa az utánuk álló szöveget nem rejti el
    (`<img style="display:none">szöveg` → `szöveg`).
  - Sortörés a rejtett elemeknél (a böngésző szerint): a `display:none` elemnek nincs doboza, ezért sem a határai, sem a benne lévő tagek
    nem törnek sort és nem tesznek szóközt (`vi<div style="display:none">x</div>agra` → `viagra`; a rejtett `<br>` és `<hr>` sem tör),
    de a nyitott `<p>`-t a rejtett blokk is lezárja. Minden más módon rejtett elem (`visibility`, `font-size`, `opacity`, `max-height`,
    `mso-hide`) helyet foglal, tehát ugyanúgy tör sort, mint a látható: `A<div style="font-size:0"><span style="font-size:14px">B` → `A\nB`.
  - A sosem megjelenő `style`, `script`, `title`, `meta`, `link`, `base` tagek nem választják szét a szót (`INLINE_TAGS`).
  - Kivétel a levél eleji (még látható szöveg előtti) rejtett "preheader" (`display:none` / `visibility:hidden`), ami `[...]` közé téve
    bekerül, összesen legfeljebb 2000 bájt; a hosszabb, szűrők ellen betett töltelékszöveg kimarad.
  - MS Teams `signedadaptivecard` rejtett base64 adat kihagyva.
  - Nem ismeri fel a CSS-osztállyal (`<style>` blokkból), a `hidden` attribútummal és a háttérrel azonos színnel rejtett szöveget.

  Kb. 450 valódi HTML-vázon a böngészővel (`innerText`) összevetve a kiszivárgó rejtett szöveg 189 ezer karakterről 184-re csökkent.
- Sortörések a böngésző megjelenítése (Chrome `innerText`) szerint, 59 mintán ellenőrizve: a `<br>` mindig egy sortörés (több `<br>`
  több üres sor; a `</br>`-t a HTML5 is `<br>`-ként értelmezi); a blokk-elemek (`BLOCK_TAGS`: `div`, `table`, `tr`, `ul`, `li`, `h1`–`h6` (a `tag_type()` szerint `h`),
  `hr`, `form`, `blockquote`, `pre`…) nyitó és záró tagje blokkhatár, ami egy sortörés, a `<p>`-é kettő (üres sor; a záró `</p>` és az
  implicit lezárás `<p>a<p>b` is). Az egymás melletti blokkhatárok nem adódnak össze, a legnagyobb számít (`</p><p>` egy üres sor,
  `<p></p>` nem ad plusz sort, `</pre><pre>` egy sortörés), a `<br>` viszont hozzáadódik (`<p>a<br></p><p>b</p>` → `a`, két üres
  sor, `b`). A legtöbb blokk-elem nyitó tagja implicit lezárja a nyitott `<p>`-t (`P_CLOSERS`, a HTML parser szabálya: `<p>a<div>b</div>c`
  → `a`, üres sor, `b`, sortörés, `c`). A whitespace-megőrző elemek (`PRE_TAGS`: `pre`, `textarea`, `listing`, `xmp`) belsejében a
  sorvégek is sortörések (a nyitó tag utáni első sorvég nem számít), így a DSN levelek `<pre>`-be írt eredeti fejlécei nem folynak
  egybe. A szöveg elején és végén nincs sortörés. Nem követett parser-trükkök: a táblázaton kívüli `tr`/`td`/`tbody`/`caption` tagokat
  a böngésző eldobja (itt blokkhatár / szóköz marad), a `textarea` és a lezárt `details` tartalmát nem mutatja (itt megmarad, a
  szűrőnek kell), a `pre` behúzását és a cellák közti tabot a whitespace-összevonás szóközzé teszi.
- A soron belüli (phrasing) elemek (`INLINE_TAGS`: `span`, `a`, `b`, `i`, `u`, `em`, `strong`,
  `abbr`, `font`, `s`, `strike`, `small`, `big`, `tt`, `sub`, `sup`, `code`, `kbd`, `samp`, `var`, `cite`, `q`, `dfn`, `mark`, `ins`,
  `del`, `bdi`, `bdo`, `time`, `data`, `label`, `nobr`, `acronym`, `blink`, a nulla szélességű `wbr` és az `img`) és a kommentek
  (`<!--…-->`, `<!…>`, `<?…>`) nem tesznek szóközt (`vi<!-- x -->agra` → `viagra`, `acco<wbr>unt` → `account`,
  `acco<img src=1px.gif>unt` → `account`), a többi ismert tag (`SPACE_TAGS`: `td`/`th`, form-vezérlők, `rt`/`rp`…) szóközt tesz.
- Az ismeretlen tagek (amik nincsenek a `HTML_TAGS`-ben: `<x>`, a Word `<o:p>`, `<st1:city>`, `<u1:p>` tagjei, saját elemek, a
  `</` + nem betű alakú bogus komment) a böngészőben soron belüli elemek, ezért itt sem törnek sort és szóközt sem tesznek:
  `vi<x></x>agra` → `viagra`, `Buda<o:p></o:p>pest` → `Budapest`. Spamben ezzel tördelik a szavakat, amit az olvasó egybeírva lát.
  Ismeretlennek számít az a tag is, aminek a neve a betűk után nem ér véget (`<style="…">`, `<br<br>`, `<p-p>`, `<h7>`; lásd
  `tag_type()`): a `<style="…">` tartalma a böngészőben látszik, tehát itt is megmarad.
- Felesleges whitespace összevonása, soronkénti strip.
- A `LINK_ATTRS` szerinti linkek (sorrendtartó deduplikálással) csak `debug=True` esetén, a debug HTML végére kerülnek
  `URL: <max. 128 karakter>` sorokként; a kinyert szövegbe nem (a Rust port ezért nem is gyűjti őket).
- A HTML entitásokat itt **nem** oldja fel (azt a `decode_payload()` teszi dekódolás után).

### `font_size_hidden(tag)`
A (whitespace nélküli, kisbetűs) tag utolsó `font-size:` értéke px-re váltva legfeljebb 2 (`0`, `1px`, `2px`, `1.5pt`, `0.1em`,
`10%`…); egység nélkül csak a `0` számít (a nem nulla egység nélküli érték érvénytelen CSS, látható), ismeretlen egység (`vw`…) látható.

- `tag`: `bytes` → **Visszatérés:** `bool`

### `max_height_hidden(tag)`
A tag utolsó `max-height:` értéke nulla-e, mértékegységgel vagy anélkül (`0`, `0px`, `0.0px`, `0!important`). A `0.5em` nem nulla, a `0%`
pedig általában hatástalan (a szülő magassága nincs megadva), ezért ezek nem számítanak rejtettnek. Az `overflow:hidden` meglétét nem vizsgálja.

- `tag`: `bytes` (whitespace nélküli, kisbetűs tag); csak akkor hívódik, ha `b'max-height:' in tag`. → **Visszatérés:** `bool`

### `opacity_hidden(tag)`
Az `opacity` alapú elrejtés: a tagban (CSS szerint az utolsó) `opacity:` értéke 0.5 alatt van-e (a `%` alak is).
A spammerek halvány szöveggel rejtik el a szűrők megtévesztésére betett szöveget; a 0.5 és feletti érték (pl. 0.9)
látható, és jellemzően éppen a spam fő szövege, ezért az nem számít rejtettnek.

- `tag`: `bytes` (whitespace nélküli, kisbetűs tag); csak akkor hívódik, ha `b'opacity:' in tag`.
- **Visszatérés:** `bool`

### `parse_rtfhead(data, charset=None)`
Az RTF dekódolásához használandó kódlap.

- `data`: `bytes` – az RTF (csak az első 4 KB-ban keresi a `\ansicpgNNNN`-t); `charset`: `str | None` – tartalék (MIME charset, ill. TNEF internet codepage).
- **Visszatérés:** `str` – sorrendben az első használható: `cpNNNN` az `\ansicpg` szerint, `charset`, végül `cp1252`.
  Csak létező **és ASCII-kompatibilis** kódlapot ad vissza (a próba: `{\rtf1 +x-}` változatlanul dekódolódik-e),
  így pl. az `utf-16*`, `utf-32*`, `utf-7` kiesik – az RTF 7 bites, a kódlap csak a nyers 8 bites bájtokhoz és a
  striprtf-nek (a `\fcharset` nélküli / ismeretlen `\fcharset`-ű fontok `\'xx` escape-jeihez) kell.
  Explicit `\ansicpg65001` esetén `cp65001`-et ad (nem `utf-8`-at), amit az `rtf_hex_encoding()` megkülönböztet.

### `rtf_hex_encoding(cp)`
A `parse_rtfhead()` kódlapjából a `\'xx` escape-ekhez átadandó kódlap: az RTF szerint ezek egybájtos ANSI
kódlapban vannak, ezért a MIME / TNEF charsetből jövő `utf-8` helyett `cp1252` (a striprtf alapértelmezése);
minden más (az explicit `\ansicpg65001` → `cp65001` is) változatlan.

### `rtf_to_text_safe(text, encoding="cp1252")`
RTF (`str`) → szöveg (`str`). Ha a striprtf elérhető, `rtf_to_text(text, encoding=encoding, errors="ignore")`;
ha nincs telepítve vagy **bármilyen kivételt** dob (pl. a striprtf `charset_map`-jében nem létező codec, hibás
szerkezet), az `rtf_fallback_text()` eredményét adja. Soha nem dob kivételt a striprtf miatt, így egy hibás
RTF csatolmány nem szakítja meg a levél feldolgozását.

### `rtf_fallback_text(text, encoding="cp1252")`
Beépített, függőség nélküli, egymenetes RTF → szöveg kinyerő (tartalék a striprtf helyett).

- A tokeneket (`rtf_token_re`: vezérlőszó, `\'xx`, szimbólum, `{`/`}`, sima szöveg) sorra illeszti, a csoportok
  állapotát (rejtett-e, `\ucN`, aktuális font) veremben tartja.
- Kihagyja a `\*`-gal kezdődő csoportokat és az `rtf_skip_groups` csoportjait (font-, szín-, stílus- és
  listatáblák, a rejtett stílusok listája önmagában is (`\lsdlockedexcept`), `\info`, kép, objektum, fejléc/lábléc, mezőkód, `\shprslt`, alakzat-tulajdonságok).
  A `\*\shpinst` és `\*\do` (szövegdobozok, régi rajzobjektumok), valamint a `\*`-gal jelölt lábjegyzet (`\*\footnote`) szövege bekerül, a `\shprslt`-másolat nem.
- Az `rtf_skip_groups` szavai a csoporton belül bárhol állhatnak, onnantól rejtenek a csoport végéig (`{\object\objw1\*\objdata …}`,
  `{ \fonttbl …}`). A `\*` viszont csak a csoport elején rejt (előtte sortörés lehet): a közepén látható szöveg is követheti (`\b\*\cs121 szöveg`).
- A `\'xx` escape-eket az aktuális font `\fcharset`-je (`rtf_font_codepages()`), ennek hiányában az `encoding`
  szerint dekódolja (az egymás utáni bájtokat együtt, így a többbájtos kódlapok is működnek); a `\uN` → Unicode
  karakter (negatív N: +65536; a tartományon kívüli, pl. `\u9999999999` U+FFFD lesz, kivétel nélkül), a `\ucN`
  szerinti helyettesítő karakterek kimaradnak. A számláló több szövegtokenen át is megmarad; kihagyás közben
  minden vezérlőszó / escape egy karakternek számít (a `\binN` a teljes bináris adattal együtt), a `{` és `}`
  pedig megszakítja a kihagyást. Negatív `\ucN` esetén a kihagyandó darabszám 0.
- A legkülső csoport bezárásával a dokumentumnak vége (mint a striprtf-ben): a záró `}` utáni rész (pl. a TNEF-ből
  jövő RTF végi NUL bájt) már nem kerül a szövegbe.
- `\par`, `\line`, `\row`… → sortörés, `\tab`, `\cell` → tab, a nevesített írásjelek (`\emdash`,
  `\lquote`…) és szimbólumok (`\~`, `\_`, `\{`…) karakterré alakulnak, minden más vezérlőszó kimarad.
- `\binN` után pontosan N karaktert átugrik (a bináris adatban kapcsos zárójel is lehet).
- A striprtf-fel ellentétben a **lábjegyzeteket megtartja**; táblázatot nem formáz, a hiperlinkeket nem
  írja ki `szöveg(url)` alakban. Valós RTF-mintán a striprtf kimenetének szavait (a lábjegyzeteken kívül)
  jellemzően teljesen visszaadja, kb. 4-5× gyorsabban.

### `rtf_font_codepages(text)`
A `{\fonttbl ...}` csoportból a fontok kódlapja: `dict[str, str]`, pl. `{'0': 'cp1250', '1': 'cp1251'}`
(`\fcharsetN` az `rtf_fcharset_cp` szerint; az ott nem szereplő, pl. `1` = default, `2` = symbol fontok
kimaradnak, azokra a dokumentum kódlapja érvényes).

### `parse_htmlhead(data, charset=None)`
A HTML `<head>` részből kiszedi a `<meta ... charset=...>` értéket.
A `charset` és az `=` közötti whitespace-t is elfogadja (pl. `<meta charset = "windows-1250">`).
Csak a levél elejét kapja meg, hogy ne kelljen a teljes HTML-t kétszer végigolvasni. Az 512 bájtos korlát a korpuszból jön: a 2574 `<body>` nélküli,
de meta kódlapos HTML 99,3%-ában a tag ezen belül véget ér (a medián a 67. bájt).

- `data`: `bytes` (a `<body` előtti rész, `<body` híján az első 512 bájtból az egész tagek), `charset`: `str | None` – alapérték, ha nincs meta.
- **Visszatérés:** `str | None` – kisbetűs charset név (vagy a bemenő alapérték).

### `html_extract_attr(rawtag, attrname)`
Egy tag belsejéből (`<` és `>` nélkül, eredeti kis-nagybetűkkel) kiveszi egy attribútum értékét
(idézőjeles, aposztrófos vagy idézőjel nélküli formában is; `data-href`-et nem találja meg `href`-ként).

- `rawtag`: `bytes`, `attrname`: `str`
- **Visszatérés:** `str | None` – UTF-8 (`mixed`) dekódolt, entitás-feloldott, strip-elt érték.

### `tag_type(tag)`
Egy (kisbetűsített, `<>` nélküli) tagból meghatározza a nevét és típusát.

- `tag`: `bytes`
- **Visszatérés:** `tuple[int, str]` = `(típus, név)`, ahol típus: `1` = nyitó, `-1` = záró,
  `0` = önzáró / void elem (`br`, `img`, `meta`, …) vagy speciális (`!` = doctype/komment, `?` = XML PI).
  A `h1`…`h6` neve `h`: a számra nincs szükség, a `h` egyben ellenőrizhető (`BLOCK_TAGS`).
  A név a HTML5 tokenizer szerint whitespace-ig, `/`-ig vagy a tag végéig tart. Ha a betűk után más áll (`style="x"`, `br<br`,
  `p-p`, `o:p`, `u1:p`, `h7`), az nem a betűkből álló tag, hanem egy másik, ismeretlen elem: ilyenkor a teljes nevet adja vissza
  (`style="x"`, `o:p`…), így a `html2text()` nem kezeli `style` blokként, `br`-ként vagy `p`-ként.

### `parse_ics(data)`
iCalendar (`.ics`) tartalomból kiszedi a leírást, ennek hiányában az esemény címét.

- `data`: `bytes`
- **Visszatérés:** `bytes` – az első nem üres `DESCRIPTION` mező (escape-ek feloldva) vagy `X-ALT-DESC;FMTTYPE=text/html` mező (annak `html2text()`
  változata), amelyik előbb jön. Ha egyik sincs, vagy csak sortörés / szóköz van benne, az első `SUMMARY` (pl. `Elfogadva: …` értekezlet-válasz); ha az
  sincs, `b''`.
- A hajtott sorokat (sortörés + szóköz vagy TAB) előbb összefűzi; a hajtás előtti szóköz a szöveg része, megmarad.
- A paraméterekben idézőjelek között kettőspont is lehet (`DESCRIPTION;ALTREP="cid:…":szöveg`).
- A `VALARM` (emlékeztető) mezőit kihagyja, azok leírása csak „Reminder”.
- Az escape-ek (`\\`, `\n` / `\N`, `\,`, `\;`) feloldása egy menetben történik: a `\\n` így
  szó szerinti `\n` marad, nem válik sortöréssé.

### `parse_docx(data)`
Word `.docx` (ZIP) fájlból a `word/document.xml` szövegét veszi ki (`w:t` elemek; `w:p`, `w:br`,
`w:tab`, `w:cr` → újsor). Az önzáró alakokat is felismeri, szóközzel és anélkül (`<w:br />`, `<w:br/>`).

- `data`: `bytes`
- **Visszatérés:** `bytes` (UTF-8); hiba esetén a kivétel `repr()`-je bájtként.

### `is_utf8(s)`
Heurisztikus UTF-8 detektor: megszámolja a helyes és hibás többbájtos szekvenciákat.

- `s`: `bytes`
- **Visszatérés:** `bool` – `True`, ha a helyes folytató bájtok száma > 4 × a hibák száma.
  (Tisztán ASCII bemenetre `False`.)
- A modul jelenleg nem használja (a `decode_payload()` szigorú UTF-8 próbát és `safe_decode()`-ot használ).

### `cesu8_pair(data, pos)`
CESU-8 / WTF-8 surrogate-pár felismerése a `pos` pozíción: `ED A0..AF xx ED B0..BF xx` (UTF-16 belső ábrázolású rendszerek,
pl. Java, régi MySQL `utf8`, JavaScript így írnak ki egy U+10000 feletti karaktert). **Visszatérés:** `(karakter, 6)` vagy `None`.
A `mixed` / `mixed_*` hibakezelők és a `decode_utf8_cesu()` használja.

### `decode_utf8_cesu(data)`
Szigorú UTF-8 dekódolás, amely a CESU-8 surrogate-párokat elfogadja és egy karakterré vonja össze; **Visszatérés:** `str`, vagy
`None`, ha bármilyen más hiba (érvénytelen bájt, magában álló surrogate) van az adatban. A `decode_payload()` és a
`safe_decode()` "gyakran UTF-8 a latin1-nek jelölt szöveg" próbája ezt használja a sima `decode("utf-8", "strict")` helyett, így a
CESU-8-at tartalmazó, charset nélküli (vagy latin1/2 jelölésű) levél sem esik vissza a cp1252 szerinti bájtonkénti értelmezésre.

### `safe_decode(data, cs, errors="mixed", hint=None)`
Hibatűrő dekódolás a `cs` kódlappal.

- `data`: `bytes`, `cs`: `str | None` (a `charset_name()` utáni név), `errors`: hibakezelő (`"mixed"` vagy `"ignore"`),
  `hint`: a MIME-szintű kódlap, ha a HTML `<meta>` felülírta (a `decode_payload()` adja át). Ha a `hint` `cp1251`, a `cs` `utf-8` és a
  bájtok cirill szövegnek látszanak (`_cyrillic_like()`), az UTF-8-ként érvénytelen bájtok a `mixed_cp1251` kezelővel cp1251 szerint
  dekódolódnak (`Добрый день!`), nem latin1/cp1252-ként.
- A **cp1251 címke önmagában nem elég**: sok latin (spanyol, német, angol `£`/`€`) levél jön tévesen `windows-1251` kódlappal, a
  MIME fejlécben és a HTML `<meta>`-ban is. Ezért ha a `cs` cp1251 (akárhonnan jött), csak akkor dekódol cp1251 szerint, ha a bájtok
  cirill szövegnek látszanak, különben a címkét hamisnak veszi és – mint az ismeretlen kódlapoknál – UTF-8 `"mixed"`-del
  (latin1/cp1252 visszaeséssel) dekódol: `Información de su cuenta`, `Grüße`, `£950,000`. A `_cyrillic_like(data)` döntése: a `C0–FF`
  bájtok (cp1251-ben `А–я`) legalább fele 3+ hosszú, egymás melletti futamban áll-e. Cirill szövegben a szavak ilyen futamok,
  latin1/2 szövegben az ékezetes betűk elszigeteltek vagy párosak (`año`, `Grüße`, `ção`), érvényes UTF-8-ban pedig két `C0–FF`
  bájt nem állhat egymás mellett (a vezető bájtot `80–BF` folytatás követi). Egy-két betűs cirill szöveg (pl. `Да` tárgy) így latinnak
  minősül, ez tudott korlát.
- **Visszatérés:** `str`. Ha a kódlap nem létezik vagy nem használható (`LookupError`: `unknown-8bit`, `base64`…;
  `UnicodeError`: `undefined`, `idna`), UTF-8 `"mixed"`-del dekódol. Ugyanígy, ha a kódlap 7 bites, shift-szekvenciás
  (`_SHIFT_CODECS`: iso-2022-jp/kr → ESC, hz → `~`, utf-7 → `+`), de a shift-jelölő elő sem fordul az adatban: akkor a kódlap
  csak ASCII-t adhatna, a 8 bites bájtok más kódlapból jönnek (pl. iso-2022-jp fejléc, latin1 szöveg), ezért a deklarált kódlapot
  figyelmen kívül hagyja. Latin1/2 (`cp1252`, `iso8859-1/2`, `cp1250`)
  kódlapnál előbb szigorú UTF-8-at próbál (`decode_utf8_cesu()`, CESU-8 párokkal is), és ha az nem megy, de az `is_utf8_mixed()` szerint UTF-8 ékezetek vannak
  benne (pl. levelezőlista-lábléc, idézett UTF-8 rész), hibatűrő UTF-8-at a `mixed_iso8859-2` / `mixed_cp1250` /
  `mixed` hibakezelővel.

### `ascii_compatible(cs)`
Az ASCII bájtok ASCII karaktert jelentenek-e a `cs` kódlapban (a `html2text()` bájtokon dolgozik, ehhez kell).

- **Visszatérés:** `bool` – ismeretlen kódlapra `True` (úgyis UTF-8 + `mixed` lesz belőle); utf-7, hz, iso-2022-*,
  utf-16/32 esetén `False`.

### `is_utf8_mixed(data, n=4)`
Van-e legalább `n` db UTF-8 kódolt magyar ékezetes betű a `data`-ban (csak latin1/2 jelölésű szövegnél használja,
más kódlapoknál tévesen is kijöhet).

- **Visszatérés:** `bool`

### `fix_mojibake(s)`
Szűk célkészletű mojibake-javítás: az UTF-8 szöveg tévesen egybájtos kódlappal dekódolt alakja (duplán kódolt levél, vagy
a `mixed` hibakezelővel bájtonként dekódolt UTF-8) visszaalakul: `Ã¡rvÃ­ztÅ±rÅ‘` → `árvíztűrő`, `â€™` → `’`, `Ã¯Â¿Â½` → `U+FFFD`.
Csak a `_ACCENT_LETTERS` és a `_MOJI_EXTRA` karaktereire, azok minden ismert alakjára (`_MOJI`, 947 alak: bájtonként latin1, cp1252,
cp1250 és `invalid_charrefs` szerinti leolvasás bármilyen keverékben, plusz az egész kódlapos dupla mojibake), egy menetben, balról
jobbra, a hosszabb alak előbb. Az általános (minden UTF-8 sorozatra kiterjedő) javítás túl kockázatos lenne; ezek az alakok valódi
szövegben nem fordulnak elő. A `fix_chars()` táblás cseréje *előtt* fut, amíg a nyers C1 karakterek megvannak, így a hibrid alakok (`â€\x9d`,
`Ă\x96`) is javulnak; a nbsp `mixed`-alakja (`Â` + szóköz) a tábla egyetlen ASCII-t tartalmazó egyszeres alakja.

- `s`: `str` → **Visszatérés:** `str`

### `fix_chars(s)`
A `fix_mojibake()` után a `_FIX_TABLE` (= `invalid_charrefs`) csere a dekódolt szövegen (C1 → cp1252 írásjelek, `Õ Û õ û` →
`Ő Ű ő ű`, nbsp, soft hyphen, láthatatlan és vezérlő karakterek…). A csere egy karakterosztályos regexszel fut (`_FIX_RE` +
`_FIX_MAP`): a kimenet ugyanaz, mint a `str.translate(_FIX_TABLE)`-é, de az a szótáras táblával PyPy-on nagyon lassú (valódi
leveleken a teljes futás 30–42%-a volt; a cserével a futás PyPy-on 26–52%-kal, CPythonon 2–4%-kal rövidebb). Az `õû → őű` csere szándékosan
feltétel nélküli: a levelek magyar / angol nyelvűek, a magyar leveleket gyakran latin1/cp1252 kódlappal vagy latin1-es
betűkészlettel írt, UTF-8-ként küldött szöveggel küldik, bennük az `õ/û` az `ő/ű` helyett áll; a ritka portugál / francia / észt
levelek valódi `õ/û`-je így `ő/ű` lesz, nyelvdetektálással nem érdemes próbálkozni.

- `s`: `str` → **Visszatérés:** `str`

### `fix_surrogates(s)`
Az RTF `\uN` párokból külön `chr()`-rel keletkezett surrogate-ok összevonása, a párosítatlanok U+FFFD-re (különben
egy későbbi `.encode("utf-8")` kivételt dobna).

- `s`: `str` → **Visszatérés:** `str`

### `mixed_decoder(unicode_error)`
A `"mixed"` codec hibakezelő implementációja (közvetlenül nem kell hívni).

- `unicode_error`: `UnicodeDecodeError`
- **Visszatérés:** `tuple[str, int]` – a hibás bájt helyettesítő karaktere (`invalid_charrefs`
  vagy latin1) és a folytatási pozíció.

---

## Fejlécek

### `hdrdecode4(h)`
RFC 2047 encoded-word-ös fejléc (pl. `=?UTF-8?B?...?=`, `=?iso-8859-2?Q?...?=`) dekódolása.

- `h`: `str | bytes` (bytes esetén UTF-8 `mixed`-del dekódolja előbb)
- **Visszatérés:** `str`

Kezeli az encoded-word-ök közti whitespace elhagyását, a hibás `==` QP-t, a padding nélküli base64-et,
és összefűzi az azonos charsetű szomszédos darabokat dekódolás előtt (a karakter közepén kettévágott
UTF-8 szekvenciák miatt). A charset nevét a `charset_name()` oldja fel (az aliasokat a codec-kereső).

### `parse_ctyp(data, hdr=b'_', ct=None)`
`Content-*: érték; param1=érték1; param2="érték 2"` típusú fejlécérték feldolgozása.

| Paraméter | Típus | Leírás |
|---|---|---|
| `data` | `bytes` | A fejléc értéke (a `:` utáni rész). |
| `hdr` | `bytes` | Kulcs, amely alá a fő érték kerül (pl. `b'_ct'`, `b'_cd'`, `b'_ce'`). |
| `ct` | `dict \| None` | Meglévő dict, amibe ír (több fejléc gyűjthető egybe); `None` → új dict. |

**Visszatérés:** `dict[bytes, bytes]` – a fő érték a `hdr` kulcs alatt, a paraméterek kisbetűs
névvel (idézőjelek levéve, idézőjelen belüli whitespace megtartva). A paraméterértékek nyersek:
az RFC 2047 / RFC 2231 dekódolás a `ct_param()` dolga.

Hibatűrés: a fő érték az első whitespace-nél vagy `;`-nél ér véget, és az őt körülvevő idézőjelek lekerülnek róla (`"text/html"`). Ha utána
hiányzik a `;`, de `=` következik, a paraméterek akkor is feldolgozódnak (`multipart/mixed boundary="x"`, `text/html charset=utf-8`).

Idézőjelek: a `"` az érték bármely pontján idézetet nyit. Az aposztróf (`'`) csak az érték
**elején** számít idézőjelnek (nem szabványos, de előfordul: `filename='x.pdf'`), és az RFC 2231
paramétereknél (`név*=`, `név*N*=`) ott sem. Így az `O'Brien.pdf` és a `filename*=UTF-8''...`
értékek épen maradnak.

### `ct_param(ct, key)`
Egy paraméter dekódolt értéke a `parse_ctyp()` dict-jéből.

- `ct`: `dict[bytes, bytes]`, `key`: `bytes` (pl. `b'filename'`, `b'name'`)
- **Visszatérés:** `str | None`. Ha van RFC 2231 alak (`key*`, `key*0*`, `key*1`…), az élvez
  elsőbbséget (`rfc2231_decode()`), különben a sima `key` érték `hdrdecode4()`-gyel. Ha egyik
  sincs: `None`.

### `rfc2231_decode(ct, key)`
RFC 2231 paraméter dekódolása: folytatósorok (`key*0`, `key*1`… sorrendben összefűzve), a
`charset'nyelv'` előtag és a `%XX` kódolás a `*`-gal jelölt darabokban. Ismeretlen charset esetén
UTF-8, a hibás bájtok a `"mixed"` hibakezelővel.

- `ct`: `dict[bytes, bytes]`, `key`: `bytes`
- **Visszatérés:** `str | None` (`None`, ha nincs ilyen RFC 2231 paraméter).

### `parse_from(h)`
`From:` fejléc szétbontása cím és név részre, **dekódolás nélkül**.

- `h`: `str`
- **Visszatérés:** `tuple[str, str]` = `(cím, név)`. Formák: `"Név" <cím>`, `Név <cím>`, `cím (Név)`
  (utóbbinál a név a zárójelekkel együtt jön vissza). Ha nincs felismerhető cím: `("", h)`.

### `decode_from(h)`
Mint a `parse_from()`, de a nevet `hdrdecode4()`-gyel dekódolja is; ha a cím csak a dekódolt névben
volt (base64-be kódolt cím), újra parse-olja.

- `h`: `str`
- **Visszatérés:** `tuple[str, str]` = `(cím, dekódolt név)`

---

## Szövegtisztítás / tokenizálás

### `remove_spamtag(text)`
A tárgysorból eltávolítja a spamszűrők által beszúrt jelöléseket (SpamAssassin, ESET, Kaspersky,
Outlook, `[SPAM]` stb.).

- `text`: `str` → **Visszatérés:** `str`

### `remove_url(text)`
URL-ek, e-mail címek és `.hu` domainek lecserélése `<URL>`, `<EMAIL>`, `<DOMAIN>` placeholderre
(normalizálás pl. ML tanításhoz).

- `text`: `str` → **Visszatérés:** `str`

### `vocab_split(preview)`
Szöveg tokenizálása szó / nem-szó darabokra úgy, hogy a darabok összefűzése visszaadja az eredetit.

- `preview`: `str`
- **Visszatérés:** `list[str]` – felváltva elválasztó (írásjel/whitespace) és szó (alfanumerikus, `isalnum()`)
  tokenek; az első elem lehet üres string, szóval végződő szövegnél a végén nincs üres elválasztó. ASCII számjegy
  (`0-9`) után a `: - / .` karakterek a tokenen belül maradnak (dátumok, telefonszámok, időpontok egyben maradnak:
  `2026.10.12`, `12:30`, `06-1/234-5678`).
- A `VOCAB_SPLIT_RE` regexszel dolgozik (`re.split`).

---

## Rust változat (eml2str_rs)

Az `eml2str()` Rust portja az `eml2str-rs/` könyvtárban van, Python-modulként is használható
(`from eml2str_rs import eml2str`, ugyanaz a hívás, visszatérési érték és kivételtípusok). A kimenete bájtra azonos a
Python változatéval, kivéve néhány CJK kódlapú szélső esetet; részletek, fordítás és benchmark:
`eml2str-rs/README.md`. A `deepspam4.py` a Rust modult használja, ha megtalálja.
Ha az `eml2str.py` `eml2str()`-t érintő részei változnak, a Rust oldalt is módosítani kell.

> **Jelenlegi eltérés (2026-12-22):** a rejtett elemek teljes tartalmának kihagyása (`HIDE_ENDERS`, lásd `html2text()`) egyelőre csak a
> Python változatban van meg, a Rust port a régi viselkedést adja (csak a következő tagig rejt, void elemek és kommentek stílusa után is).
> A Python változat kikényszerítése a `deepspam4.py`-ban: `DEEPSPAM_EML2STR=python`.

## Tipikus használat

```python
from eml2str import eml2str, get_mimedata, decode_from, hdrdecode4

raw = open("level.eml", "rb").read()

text = eml2str(raw)                     # csak a törzs szövege
res = eml2str(raw, ds2=True)            # (subject, text), ha van subject
info, blocks = get_mimedata(raw)        # MIME-fa debug nézethez

addr, name = decode_from('=?UTF-8?B?S292w6FjcyBKw6Fub3M=?= <kj@example.hu>')
```
