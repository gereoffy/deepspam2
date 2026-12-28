
import io
import os
import sys
import mmap
import codecs
import encodings
import re
import zipfile
from itertools import islice

from binascii import a2b_qp,a2b_base64
from urllib.parse import unquote_to_bytes

from html import unescape  #  https://docs.python.org/3/library/html.html

try:
  from striprtf import rtf_to_text
  rtf_support=True
except ImportError:
  rtf_support=False

try:
  from tnef_mini import parse_tnef_body
  tnef_support=True
except ImportError:
  tnef_support=False

# Karakterkeszlet-nevek, amiket a Python nem ismer, de levelekben / HTML-ben / RTF-ben elofordulnak.
# Egy codec-keresot regisztralunk rajuk, igy barmelyik decode() / codecs.lookup() felismeri oket (a striprtf-ben
# is), nem kell minden dekodolas elott kulon lekepezni. A Python a keresonek csak az altala nem ismert neveket adja
# at, normalizalva (kisbetu, a nem alfanumerikus reszek '_'-ra cserelve, pl. 'X-Mac-CE' -> 'x_mac_ce').
codec_aliases = {
    'cp-850':              'cp850',
    '_iso-2022-jp$esc':    'iso-2022-jp',
    'windows-874':         'cp874',
    'x-mac-ce':            'maccentraleurope',
    'iso-8859-8-i':        'iso-8859-8',
    'unicode-1-1-utf-8':   'utf-8',

    # source: /usr/local/lib/python3.10/dist-packages/webencodings/labels.py
    'iso-88-2':            'iso-8859-2',
    'iso88592':            'iso-8859-2',
    'iso88593':            'iso-8859-3',
    'iso88594':            'iso-8859-4',
    'iso88595':            'iso-8859-5',
    'csiso88596e':         'iso-8859-6',
    'csiso88596i':         'iso-8859-6',
    'iso-8859-6-e':        'iso-8859-6',
    'iso-8859-6-i':        'iso-8859-6',
    'iso88596':            'iso-8859-6',
    'iso88597':            'iso-8859-7',
    'sun_eu_greek':        'iso-8859-7',
    'csiso88598e':         'iso-8859-8',
    'iso-8859-8-e':        'iso-8859-8',
    'iso88598':            'iso-8859-8',
    'visual':              'iso-8859-8',
    'csiso88598i':         'iso-8859-8',  # iso-8859-8-i: a logikai irasirany jelolese, a dekodolas ugyanaz
    'logical':             'iso-8859-8',
    'iso885910':           'iso-8859-10',
    'dos-874':             'iso-8859-11',
    'iso885911':           'iso-8859-11',
    'iso885913':           'iso-8859-13',
    'iso885914':           'iso-8859-14',
    'csisolatin9':         'iso-8859-15',
    'iso885915':           'iso-8859-15',
    'koi':                 'koi8-r',
    'koi8':                'koi8-r',
    'csmacintosh':         'macintosh',
    'mac':                 'macintosh',
    'x-mac-roman':         'macintosh',
    'x-cp1250':            'windows-1250',
    'x-cp1251':            'windows-1251',
    'iso88591':            'windows-1252',
    'x-cp1252':            'windows-1252',
    'x-cp1253':            'windows-1253',
    'iso88599':            'windows-1254',
    'x-cp1254':            'windows-1254',
    'x-cp1255':            'windows-1255',
    'x-cp1256':            'windows-1256',
    'x-cp1257':            'windows-1257',
    'x-cp1258':            'windows-1258',
    'x-mac-cyrillic':      'mac-cyrillic',
    'x-mac-ukrainian':     'mac-cyrillic',
    'csgb2312':            'gbk',
    'gb_2312':             'gbk',
    'gb_2312-80':          'gbk',
    'x-gbk':               'gbk',
    'cn-big5':             'big5hkscs',
    'x-x-big5':            'big5hkscs',
    'cseucpkdfmtjapanese': 'euc-jp',
    'x-euc-jp':            'euc-jp',
    'windows-31j':         'cp932',
    'x-sjis':              'cp932',
    'cseuckr':             'cp949',
    'csksc56011987':       'cp949',
    'iso-ir-149':          'cp949',
    'ks_c_5601-1989':      'cp949',
    'ksc_5601':            'cp949',
    'windows-949':         'cp949',

    # a striprtf charset_map-jenek nem letezo mac_* codec-nevei (\fcharset77..89); a hebrew / thai kozelites
    'mac_ce':              'mac_latin2',
    'mac_rumanian':        'mac_romanian',
    'mac_ukrainian':       'mac_cyrillic',
    'mac_japanese':        'shift_jis',
    'mac_chinesetrad':     'big5',
    'mac_chinesesimp':     'gbk',
    'mac_korean':          'euc_kr',
    'mac_hebrew':          'cp1255',
    'mac_thai':            'cp874',
}
_codec_aliases = {encodings.normalize_encoding(k).lower(): v for k, v in codec_aliases.items()}

def _codec_alias_search(name):
    target = _codec_aliases.get(name)
    if target:
        try: return codecs.lookup(target)
        except LookupError: pass
    return None

codecs.register(_codec_alias_search)

# Szandekos felulirasok: ezeket a neveket a Python is ismeri, de mashogy dekodolna (a WHATWG / bongeszok szerint
# pl. a latin1 / us-ascii valojaban windows-1252). A codec-kereso ezeket nem kapja meg, es globalisan sem szabad
# atirni oket (az email modul, a tokenizerek stb. a pontos latin-1-re epitenek), ezert csak a sajat dekodolasainknal
# alkalmazzuk, a charset_name() fuggvenyen keresztul.
charset_overrides = {
    'utf-16':              'utf-16le',
    'tis-620':             'iso-8859-11',
    'ansi_x3.4-1968':      'windows-1252',
    'ascii':               'windows-1252',
    'cp819':               'windows-1252',
    'csisolatin1':         'windows-1252',
    'ibm819':              'windows-1252',
    'iso-8859-1':          'windows-1252',
    'iso-ir-100':          'windows-1252',
    'iso8859-1':           'windows-1252',
    'iso_8859-1':          'windows-1252',
    'iso_8859-1:1987':     'windows-1252',
    'l1':                  'windows-1252',
    'latin1':              'windows-1252',
    'us-ascii':            'windows-1252',
    'csisolatin5':         'windows-1254',
    'iso-8859-9':          'windows-1254',
    'iso-ir-148':          'windows-1254',
    'iso8859-9':           'windows-1254',
    'iso_8859-9':          'windows-1254',
    'iso_8859-9:1989':     'windows-1254',
    'l5':                  'windows-1254',
    'latin5':              'windows-1254',
    'chinese':             'gbk',
    'csiso58gb231280':     'gbk',
    'gb2312':              'gbk',
    'iso-ir-58':           'gbk',
    # WHATWG: a big5 valojaban Big5-HKSCS, a shift_jis windows-31j (cp932), az euc-kr windows-949 (cp949), ezek bovebbek
    'big5':                'big5hkscs',
    'big5-tw':             'big5hkscs',
    'csbig5':              'big5hkscs',
    'csshiftjis':          'cp932',
    'shift-jis':           'cp932',
    'shift_jis':           'cp932',
    'sjis':                'cp932',
    'euc-kr':              'cp949',
    'euc_kr':              'cp949',
    'euckr':               'cp949',
    'korean':              'cp949',
    'ks_c_5601':           'cp949',
    'ks_c_5601-1987':      'cp949',
    'ksc5601':             'cp949',
}

def charset_name(cset):
    # MIME / HTML charset nev -> a dekodolashoz hasznalando nev (a felulirasok alkalmazasa; az aliasokat a codec-kereso intezi)
    return charset_overrides.get(cset.lower(), cset) if cset else cset


# based on:  /usr/lib/python3.10/html/__init__.py
invalid_charrefs = {
    # ascii control codes:
    0x00: ' ',       # REPLACEMENT CHARACTER
    0x01: '',
    0x02: '',
    0x03: '',
    0x04: '',
    0x05: '',
    0x06: '',
    0x07: '',        # BELL (ascii 7)
    0x08: '',        # BS (ascii 8) - backspace
#   0x09: '\t',      # HT (ascii 9) - horizontal TAB
#   0x0A: '\r',      # CR (ascii 10) - line feed
    0x0B: '\n',      # VT (ascii 11) - vertical tabulation
    0x0C: '\n',      # FF (ascii 12) - form feed
#   0x0D: '\n',      # LF (ascii 13) - carriage return
    0x0E: '',
    0x0F: '',
    0x10: '',
    0x11: '',
    0x12: '',
    0x13: '',
    0x14: '',
    0x15: '',
    0x16: '',
    0x17: '',
    0x18: '',
    0x19: '',
    0x1A: '',
    0x1B: '^[',      # ESC (ascii 27) - ESCAPE!
    0x1C: '\n',      # FS (ascii 28) - file separator
    0x1D: '\n',      # GS (ascii 29) - group separator
    0x1E: '\n',      # RS (ascii 30) - record separator
    0x1F: ' ',       # US (ascii 31) - unit separator
    0x7F: '',        # DEL
    # 8-bit chars of cp1250(preferred) or cp1252:  (missing from latin1/latin2)
    0x80: '\u20ac',  # EURO SIGN
    0x81: '',        # <control>
    0x82: '\u201a',  # SINGLE LOW-9 QUOTATION MARK
    0x83: '\u0192',  # LATIN SMALL LETTER F WITH HOOK
    0x84: '\u201e',  # DOUBLE LOW-9 QUOTATION MARK
    0x85: '\u2026',  # HORIZONTAL ELLIPSIS
    0x86: '\u2020',  # DAGGER
    0x87: '\u2021',  # DOUBLE DAGGER
    0x88: '\u20ac',  # EURO SIGN (cp1251 0x88; cp1252-ben ez a MODIFIER LETTER CIRCUMFLEX ACCENT U+02C6 lenne, de az onallo betukent nem fordul elo, cp1250-ben nincs 0x88)
    0x89: '\u2030',  # PER MILLE SIGN
    0x8a: '\u0160',  # LATIN CAPITAL LETTER S WITH CARON
    0x8b: '\u2039',  # SINGLE LEFT-POINTING ANGLE QUOTATION MARK
    0x8c: '\u015a',  # CP1250-bol (cp1252: CAPITAL LIGATURE OE)
    0x8d: '\u0164',  # CP1250-bol :)
    0x8e: '\u017d',  # LATIN CAPITAL LETTER Z WITH CARON
    0x8f: '\u0179',  # CP1250-bol :)
    0x90: '',        # <control>
    0x91: '\u2018',  # LEFT SINGLE QUOTATION MARK
    0x92: '\u2019',  # RIGHT SINGLE QUOTATION MARK
    0x93: '\u201c',  # LEFT DOUBLE QUOTATION MARK
    0x94: '\u201d',  # RIGHT DOUBLE QUOTATION MARK
    0x95: '\u2022',  # BULLET
    0x96: '\u2013',  # EN DASH
    0x97: '\u2014',  # EM DASH
    0x98: '\u02dc',  # SMALL TILDE
    0x99: '\u2122',  # TRADE MARK SIGN
    0x9a: '\u0161',  # LATIN SMALL LETTER S WITH CARON
    0x9b: '\u203a',  # SINGLE RIGHT-POINTING ANGLE QUOTATION MARK
    0x9c: '\u015b',  # CP1250-bol (cp1252: SMALL LIGATURE OE)
    0x9d: '\u0165',  # CP1250-bol :)
    0x9e: '\u017e',  # LATIN SMALL LETTER Z WITH CARON
    0x9f: '\u017a',  # CP1250-bol (cp1252: CAPITAL LETTER Y WITH DIAERESIS)
    0xA0: ' ',       # &nbsp Unicode Character 'NO-BREAK SPACE' (U+00A0)
    0xAD: '',        # &shy SOFT HYPHEN  https://stackoverflow.com/questions/34835786/what-is-shy-and-how-do-i-get-rid-of-it
    # csak ezek ternek el a magyar abc-ben a latin1 es latin2 kozott, inkabb a latin2-eset hasznaljuk ezekbol:
    0xD5: '\u0150',  # O~ => O"
    0xDB: '\u0170',  # U^ => U"
    0xF5: '\u0151',  # o~ => o"
    0xFB: '\u0171',  # u^ => u"
    # lathatatlan (nulla szelessegu) karakterek: (lasd widechars.ZERO_WIDTH_CF)
    0x034F: '',      # combining grapheme joiner
    0x2009: ' ',     # Thin Space
    0x200A: ' ',     # Hair Space - lehet, hogy ezt is el kene dobni, mert ugyse latszik?
    0x200B: '',      # zero width space
    0x200C: '',      # zero width non-joiner
    0x200D: '',      # zero width joiner
    0x200E: '',      # left-to-right mark
    0x200F: '',      # right-to-left mark
    0x2028: '\n',    # line separator -> sortores (mint a html2text a <br>-t), a szavak ne ragadjanak ossze
    0x2029: '\n',    # paragraph separator -> sortores
    0x202A: '',      # left-to-right embedding
    0x202B: '',      # right-to-left embedding
    0x202C: '',      # pop directional formatting
    0x202D: '',      # left-to-right override
    0x202E: '',      # right-to-left override
    0x202F: ' ',     # Narrow No-Break Space (NNBSP)
    0x2060: '',      # word joiner
    0x2061: '',      # function application
    0x2062: '',      # invisible times
    0x2063: '',      # invisible separator
    0x2064: '',      # Invisible Plus
    0x2065: '',      # <invalid code>
    0x2066: '',      # left-to-right isolate (a 202A-202E modern megfeleloi)
    0x2067: '',      # right-to-left isolate
    0x2068: '',      # first strong isolate
    0x2069: '',      # pop directional isolate
    0x206A: '',      # inhibit symmetric swapping (elavult formazok)
    0x206B: '',      # activate symmetric swapping
    0x206C: '',      # inhibit arabic form shaping
    0x206D: '',      # activate arabic form shaping
    0x206E: '',      # national digit shapes
    0x206F: '',      # nominal digit shapes
    0xFE0E: '',      # Variation selector:  The character U+FE0E VARIATION SELECTOR-15 (VS15), used to request a text presentation for an emoji character.
    0xFE0F: '',      # Variation selector:  The character U+FE0F VARIATION SELECTOR-16 (VS16), used to request an emoji presentation for an emoji character.
    0xFEFF: ''       # BOM, ZWNBSP, ZERO WIDTH NO-BREAK SPACE. Unicode Hexadecimal: 0xFEFF. Unicode Decimal: 65279
}


def cesu8_pair(data,pos):
    # CESU-8 / WTF-8: az UTF-16 surrogate par (pl. emoji) 2x3 byte-kent kodolva (ED A0..AF xx ED B0..BF xx), a szigoru utf-8 elutasitja.
    # Ha ez all pos-tol, a teljes karakter (U+10000..) es a hossz (6), kulonben None
    if pos+6<=len(data) and data[pos]==0xED and 0xA0<=data[pos+1]<=0xAF and 0x80<=data[pos+2]<=0xBF \
       and data[pos+3]==0xED and 0xB0<=data[pos+4]<=0xBF and 0x80<=data[pos+5]<=0xBF:
        hi=0xD000|((data[pos+1]&0x3F)<<6)|(data[pos+2]&0x3F)
        lo=0xD000|((data[pos+4]&0x3F)<<6)|(data[pos+5]&0x3F)
        return chr(0x10000+((hi-0xD800)<<10)+(lo-0xDC00)), 6
    return None

def decode_utf8_cesu(data):
    # szigoru utf-8, de a CESU-8 surrogate-parokat (cesu8_pair) elfogadja es osszevonja; None, ha barmi mas hiba van benne
    # (a decode_payload es a safe_decode "gyakran utf-8 a latin1-nek jelolt szoveg" probaja: a CESU-8 miatt ne essen vissza cp1252-re)
    try: return data.decode("utf-8","strict")
    except UnicodeDecodeError: pass
    if b'\xed\xa0' not in data and b'\xed\xa1' not in data and not any(bytes([0xed,x]) in data for x in range(0xa2,0xb0)): return None  # nincs high surrogate
    try: return data.decode("utf-8","surrogatepass").encode("utf-16","surrogatepass").decode("utf-16")  # parok osszevonasa; magaban allo surrogate -> hiba
    except UnicodeDecodeError: return None

def mixed_decoder(unicode_error):
    position = unicode_error.start
    cesu = cesu8_pair(unicode_error.object, position)
    if cesu: return cesu[0], position + cesu[1]
#    new_char = unicode_error.object[position:position+1]
#    new_char = new_char.decode("iso8859-1","ignore")
    new_char = unicode_error.object[position] # csak 1 byte kell!
    new_char = invalid_charrefs.get(new_char, chr(new_char))  #  80..9F kozott mindenfele specko irasjelek vannak, afolott meg az unicode ugyanaz mint a latin1
#    print(new_char)
#    print(type(new_char))
#    print(len(new_char))
    return new_char, position + 1

codecs.register_error("mixed", mixed_decoder)

def _mixed_factory(cs,lo=0xa0):
    # mint a mixed, de a lo..FF byte-ok a megadott kodlap szerint: latin2 / cp1250-nel A0..FF (a 80..9F ott C1 vezerlo, marad az
    # invalid_charrefs cp1252-irasjele), cp1251-nel 80..FF (ott a 80..9F is cirill betu: Ђ Љ Њ... es az irasjelek); a kodlapban
    # nem definialt byte (cp1251 0x98) az invalid_charrefs szerint
    tbl=bytes(range(lo,0x100)).decode(cs,"replace")
    def handler(e):
        cesu=cesu8_pair(e.object,e.start)
        if cesu: return cesu[0], e.start+cesu[1]
        b=e.object[e.start]
        return (tbl[b-lo] if b>=lo and tbl[b-lo]!="\ufffd" else invalid_charrefs.get(b,chr(b)), e.start+1)
    return handler
for _cs,_lo in (("iso8859-2",0xa0),("cp1250",0xa0),("cp1251",0x80)): codecs.register_error("mixed_"+_cs,_mixed_factory(_cs,_lo))

# 7 bites, shift-szekvencias kodlapok (a kanonikus codec-nev -> a shift-jelolo byte): ha a jelolo elo sem fordul az adatban,
# a kodlap csak ASCII-t adhatna, tehat a 8 bites byte-ok mas kodlapbol jonnek (pl. iso-2022-jp fejlec, latin1 szoveg) ->
# a safe_decode ilyenkor az ismeretlen kodlapokkal azonos utf-8 + latin1/cp1252 visszaesest hasznalja
_SHIFT_CODECS={'iso2022_jp':b'\x1b','iso2022_jp_1':b'\x1b','iso2022_jp_2':b'\x1b','iso2022_jp_2004':b'\x1b','iso2022_jp_3':b'\x1b',
    'iso2022_jp_ext':b'\x1b','iso2022_kr':b'\x1b','hz':b'~','utf-7':b'+'}  # a kanonikus nev 'utf-7' (nem utf_7)

_HIGH_RE=re.compile(rb'[\xc0-\xff]+')
def _cyrillic_like(data):
    # cp1251 (cirill) szoveg-e: a C0-FF byte-ok (А-я) tobbsege 3+ hosszu futamban all (a cirill szavak), mig latin1/2 szovegben az
    # ekezetes betuk elszigeteltek vagy parosak (año, Grüße, ção), ervenyes utf-8-ban pedig ket C0-FF byte nem allhat egymas
    # mellett (a lead-et 80-BF folytato koveti). Rovid orosz targyra (egy szo) is igaz, latin szovegre gyakorlatilag soha.
    highs=runs=0
    for m in _HIGH_RE.finditer(data):
        n=m.end()-m.start(); highs+=n
        if n>=3: runs+=n
    return highs>0 and runs*2>=highs

def safe_decode(data,cs,errors="mixed",hint=None):
    # dekodolas a cs kodlappal; ha az nem letezik vagy nem hasznalhato (LookupError: unknown-8bit, iso-2022-cn, base64...,
    # UnicodeError: undefined, idna, ami a 'mixed'-et sem tamogatja), akkor utf-8 + mixed (latin1/cp1252 visszaesessel).
    # Latin1/2 kodlapnal, ha utf-8 magyar ekezetek vannak benne (is_utf8_mixed), hibaturo utf-8, ahol az ervenytelen
    # byte-ok a megadott kodlap szerint dekodolodnak (pl. levelezolista footer, idezett utf-8 resz)
    # hint: a MIME-szintu (levelfejlecbeli) kodlap, ha a html <meta> felulirta utf-8-ra: az utf-8-kent ervenytelen byte-ok (pl. cp1251 resz
    # az utf-8-nak jelolt html-ben) ilyenkor a MIME kodlap szerint dekodolodnak, nem latin1/cp1252-kent
    try:
        cs=codecs.lookup(cs or "utf-8").name
        if hint and cs=="utf-8" and errors=="mixed":
            try: hint=codecs.lookup(hint).name
            except LookupError: hint=None
            # csak ha a byte-ok tenyleg ilyen szovegnek latszanak: a MIME cimke gyakran hamis (windows-1251 cimkes, de latin1 spanyol level)
            if hint=="cp1251" and _cyrillic_like(data): errors="mixed_cp1251"
        # a cp1251 cimke onmagaban nem eleg (sok latin level jon tevesen windows-1251-kent): csak cirillnek latszo byte-okra hihetunk neki,
        # kulonben utf-8 + latin1/cp1252 visszaeses, mint az ismeretlen kodlapoknal
        if cs=="cp1251" and not _cyrillic_like(data): return data.decode("utf-8","mixed")
        if cs in _SHIFT_CODECS and _SHIFT_CODECS[cs] not in data: return data.decode("utf-8","mixed") # shift nelkul a kodlap nem ervenyes
        if cs in ["cp1252","iso8859-1","iso8859-2","cp1250"]: # latin1/2 kanonikus nevei (a charset_name utan a latin1/us-ascii mar cp1252)
            u=decode_utf8_cesu(data)  # gyakran utf-8 a latin1/2-nek jelolt szoveg (rovid fejlecekben is); CESU-8 parokkal is
            if u is not None: return u
            if is_utf8_mixed(data): return data.decode("utf-8","mixed_"+cs if cs in ("iso8859-2","cp1250") else "mixed")
        return data.decode(cs,errors)
    except (LookupError,UnicodeError): return data.decode("utf-8","mixed")

_ASCII_PROBE=b'<body +x- ~~ \x1b$B>'  # utf-7 (+x-), hz (~~), iso-2022 (ESC $ B), utf-16/32 (paratlan hossz) mind elrontja

def ascii_compatible(cs):
    # az ASCII byte-ok ASCII karaktert jelentenek-e ebben a kodlapban (a html2text byte-okon dolgozik, ehhez kell);
    # ismeretlen kodlap: igen, mert ugyis utf-8 + mixed lesz belole
    try: return _ASCII_PROBE.decode(cs)==_ASCII_PROBE.decode("ascii")
    except LookupError: return True
    except UnicodeError: return False

# Az invalid_charrefs-t a 'mixed' hibakezelok (byte -> karakter, a dekoder altal hibasnak jelzett 0x80-0xFF byte-okra) es a
# fix_chars() (kodpont -> csere a teljes dekodolt szovegen) is hasznalja. Az õ/Õ/û/Û -> ő/Ő/ű/Ű csere szandekosan feltetel
# nelkul fut: a leveleink magyar / angol nyelvuek, es a magyar leveleket gyakran latin1/cp1252 kodlappal vagy latin1-es
# betukeszlettel irt, utf-8-kent kuldott szoveggel kuldik, bennuk az õ/û az ő/ű helyett all. (A ritka portugal / francia / eszt
# levelek valodi õ/û-je igy ő/ű lesz; nyelvdetektalassal probalkozni nem erdemes.)
_FIX_TABLE=dict(invalid_charrefs)  # a fix_chars() tablaja: kodpont -> csere ('' = torles)
# A fix_chars() ezzel a kettovel cserel: a tabla osszes kulcsa egy karakterosztalyban + karakter -> csere szotar. Mindketto
# importkor epul a tablabol, igy uj / torolt sor utan mashoz nem kell nyulni. (A kimenet ugyanaz, mint a
# str.translate(_FIX_TABLE)-e, de az a szotaras tablaval PyPy-on nagyon lassu: valodi leveleken a teljes futas 30-42%-a volt.)
_FIX_MAP={chr(k):v for k,v in _FIX_TABLE.items()}
_FIX_RE=re.compile('['+''.join(re.escape(chr(k)) for k in sorted(_FIX_TABLE))+']')

_ACCENT_LETTERS="áéíóöőúüűÁÉÍÓÖŐÚÜŰäÄß"  # a magyar es a hianyzo nemet ekezetes betuk: ebbol epul az is_utf8_mixed() regexe (_ACCENT_U8) es a fix_mojibake() tablaja (_MOJI)

# Mojibake: utf-8 szoveg tevesen egybyte-os kodlappal dekodolva (duplan kodolt level, vagy a 'mixed' hibakezelovel bajtonkent
# dekodolt utf-8): "Ã¡rvÃ­ztÅ±rÅ‘" -> "árvíztűrő", "â€™" -> "’". Csak egy szuk, biztonsagos celkeszletre: az ekezetes betuk
# (_ACCENT_LETTERS) es nehany gyakori irasjel / szokoz (_MOJI_EXTRA, lasd lent); az altalanos (minden utf-8 sorozatra
# kiterjedo) javitas tul kockazatos lenne, ezek a sorozatok viszont valodi szovegben nem fordulnak elo.
# A celkarakter utf-8 byte-jait a hibas dekodolas byte-onkent kepezi le, es egy szovegen belul is keveredhetnek a lekepezesek
# (pl. html &#128; -> € a HTML5 tabla szerint, de &#157; -> nyers U+009D; vagy a kezdobyte cp1250 szerint Ă, a folytato nyers C1):
# ezert az egyszeres alakok a byte-onkenti lehetosegek (latin1 chr(), cp1252, cp1250, invalid_charrefs) minden kombinacioja
# (_moji_byte_alts, _moji_forms): Ã¡, Ăˇ, Å‘, Ĺ‘, â€™, â€\x99, Ă\x96... A dupla mojibake (az egyszeres alak ujra utf-8 -> kodlap
# korre: Ã¯Â¿Â½ -> U+FFFD) csak egesz kodlapos alakokkal (latin1, cp1252, cp1250, mixed), kulonben robbanna a tabla.
# irasjelek es jelek: a Latin-1 A1-BF blokk (¡ ¢ £ § ° ± « » ¿ © · ® ...: Â¢, Â£, Â«), a cp1252 irasjelei ’ ‘ ‚ – — „ “ ” ‹ › … • ‡ ‰
# € ™ ˆ ˜ ƒ (â€™, â€ž, â„¢, â‚¬...; a † nincs koztuk: az alakja "â€" + nbsp/szokoz, ami csonka mojibake utan is all), a ❤ (âť¤),
# a U+FFFD csere-karakter, a VS15/VS16 emoji-szelektorok (ï¸Ź; a fix_chars() tablaja utana eldobja oket),
# a nbsp (Â + nbsp / Ã‚Â + nbsp szemet) es a tipografiai szokozok U+2000-200A, U+202F (â€‰, â€Š...; a nbsp-t es a keskeny
# szokozoket a fix_chars() tablaja utana sima szokozre csereli, a shy-t eldobja)
_MOJI_EXTRA=("".join(chr(c) for c in range(0xa1,0xc0))+"\u2018\u2019\u201a\u2013\u2014\u201e\u201c\u201d\u2039\u203a\u2026\u2022\u2021\u2030"
            "\u20ac\u2122\u02c6\u02dc\u0192\u2764\ufffd\ufe0e\ufe0f\u00a0\u202f"+"".join(chr(c) for c in range(0x2000,0x200b)))
_MOJI={}
def _moji_byte_alts(x):
    # egy byte lehetseges hibas leolvasasai: nyers latin1 (chr), cp1252, cp1250, invalid_charrefs (mixed hibakezelo / HTML5 &#N;)
    alts={chr(x)}
    for _cp in ("cp1252","cp1250"):
        try: alts.add(bytes([x]).decode(_cp))
        except UnicodeDecodeError: pass
    _t=invalid_charrefs.get(x)
    if _t and len(_t)==1: alts.add(_t)  # a nbsp (A0) itt sima szokoz: "Â " a mixed hibakezelo utan
    return alts
def _moji_forms(b,full=False):
    # egy utf-8 byte-sorozat lehetseges hibas dekodolasai (str-ek): full=True a byte-onkenti alternativak minden kombinacioja,
    # kulonben csak az egesz kodlapos alakok (ures, ha a kodlapban nincs definialva valamelyik byte) es a mixed hibakezelo alakja
    if full:
        out={""}
        for x in b: out={t+a for t in out for a in _moji_byte_alts(x)}
        return out
    out=set()
    for _cp in ("latin-1","cp1252","cp1250"):
        _t=b.decode(_cp,"ignore")
        if len(_t)==len(b): out.add(_t)
    _t="".join(invalid_charrefs.get(x,chr(x)) if i else chr(x) for i,x in enumerate(b))  # mixed: a kezdobyte chr(), a tobbi invalid_charrefs
    if len(_t)==len(b): out.add(_t)
    return out
for _c in _ACCENT_LETTERS+_MOJI_EXTRA:
    for _t in _moji_forms(_c.encode("utf-8"),True):
        _c2=_MOJI.get(_t,_c)
        assert _c2==_c or (_c2.isspace() and _c.isspace()), (_t,_c,_c2)  # ket celkarakternek nem lehet kozos alakja, kiveve ket szokozt (U+2000 / U+2008: a 0x80 es a 0x88 is euro -> "â€€"): az elso (U+2000) marad
        _MOJI[_t]=_c2
        for _t2 in _moji_forms(_t.encode("utf-8")): _MOJI.setdefault(_t2,_c2)  # dupla (az egyszeres alak elsobbseget elvez)
_MOJI_RE=re.compile("|".join(re.escape(k) for k in sorted(_MOJI,key=lambda k:(-len(k),k))))  # pontosan az ismert alakok, a hosszabb elobb
_MOJI_LEADS={k[0] for k in _MOJI}  # az alakok elso karakterei a gyorsuthoz

def fix_mojibake(s):
    # a _MOJI parok csereje (egy menet; a fix_chars() tablas csereje elott kell, amig a C1 karakterek meg megvannak)
    if not any(c in s for c in _MOJI_LEADS): return s # gyorsut: egyik par elso karaktere sincs a szovegben
    return _MOJI_RE.sub(lambda m: _MOJI[m.group()], s)

def fix_chars(s):
    # az invalid_charrefs csere a dekodolt szovegen (C1 -> cp1252 irasjelek, Õ Û õ û -> Ő Ű ő ű, nbsp, shy...)
    # (ugyanaz, mint a ''.join([invalid_charrefs.get(ord(c),c) for c in s]), csak gyorsabb; lasd a _FIX_RE-nel)
    return _FIX_RE.sub(lambda m: _FIX_MAP[m.group()], fix_mojibake(s))

# a utf-32-le elobb kell, mint a vele azonosan kezdodo utf-16-le
BOMS=((codecs.BOM_UTF8,"utf-8"),(codecs.BOM_UTF32_LE,"utf-32-le"),(codecs.BOM_UTF32_BE,"utf-32-be"),
      (codecs.BOM_UTF16_LE,"utf-16-le"),(codecs.BOM_UTF16_BE,"utf-16-be"))


def _accent_u8_re():
    # utf-8 kodolt ekezetes betuk (_ACCENT_LETTERS), a kezdobyte-onkent csoportositva: \xc3[...]|\xc5[...]
    by_lead={}
    for c in _ACCENT_LETTERS: by_lead.setdefault(c.encode("utf-8")[0:1],[]).append(c.encode("utf-8")[1:2])
    return re.compile(b"|".join(re.escape(k)+b"["+b"".join(re.escape(t) for t in sorted(v))+b"]" for k,v in sorted(by_lead.items())))
_ACCENT_U8=_accent_u8_re()

def is_utf8_mixed(data,n=4):
    # van-e legalabb n db utf-8 kodolt magyar ekezetes betu (csak latin1/2 deklaralt kodlapnal hasznaljuk,
    # mas kodlapoknal tevesen is kijohet: gbk "好。" = C3 A1, euc-kr 처 = C3 B3, cp1251 "Гі" = C3 B3)
    return sum(1 for _ in islice(_ACCENT_U8.finditer(data),n))>=n


# Mely tag-ek mely attributumaban keressuk az URL-t.
# Bovitheto pl. 'meta' + 'content' (refresh redirect), 'srcset' stb. igeny szerint.
LINK_ATTRS = {
    'a':      'href',
    'area':   'href',
    'base':   'href',
    'link':   'href',
#    'img':    'src',
    'iframe': 'src',
    'frame':  'src',
    'form':   'action',
}

ATTR_RE_CACHE = {}

# Kiszedi egy attributum erteket egy RAW (eredeti case-u!) tag-bol.
def html_extract_attr(rawtag, attrname):
    if attrname not in ATTR_RE_CACHE:
        # (?<![\w-]) -> ne talaljon pl. "xhref"-et vagy "data-href"-et
        ATTR_RE_CACHE[attrname] = re.compile(
            rb'(?<![\w-])' + attrname.encode('ascii') +
            rb'\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))',
            re.IGNORECASE)
    m=ATTR_RE_CACHE[attrname].search(rawtag)
    if not m: return None
    val = m.group(1) or m.group(2) or m.group(3) or b''
    return unescape(val.decode("utf-8","mixed")).strip()


#  <meta content="text/html; charset=utf-8" http-equiv="Content-Type"/>
#  <meta content="utf-8" name="charset"/>
#  <meta charset="utf-8"/>

def parse_rtfhead(data,charset=None):
  # az RTF sajat kodlapja (\ansicpgNNNN a fejlecben), ha az nincs vagy nem hasznalhato, akkor charset,
  # vegul cp1252. Mindig letezo es ASCII-kompatibilis kodlapot ad (pl. utf-16 nem jo: az RTF 7 bites, a
  # kodlap csak a nyers 8 bites byte-okhoz, es a striprtf-nek a \fcharset nelkuli / ismeretlen fcharset-u fontokhoz kell)
  m=re.search(rb'\\ansicpg(\d{1,5})',data[:4096])
  for cp in ("cp"+m.group(1).decode() if m else None,charset,"cp1252"):
    try:
      if cp and b'{\\rtf1 +x-}'.decode(cp)=='{\\rtf1 +x-}': return cp  # a +x- az utf-7 miatt
    except (LookupError,UnicodeError): pass
  return "cp1252"

def rtf_hex_encoding(cp):
  # a parse_rtfhead() kodlapjabol a striprtf-nek atadando kodlap a \'xx escape-ekhez: ezek az RTF szerint
  # egybajtos ANSI kodlapban vannak, ezert a MIME / TNEF charset-bol jovo utf-8 helyett cp1252 (a striprtf
  # default-ja). Az RTF-ben explicit \ansicpg65001 a parse_rtfhead()-tol "cp65001"-kent jon, az marad.
  return "cp1252" if cp.lower() in ("utf-8","utf8") else cp

# a durva RTF szoveg-kinyero tokenjei: \szo[szam], \'xx, \X (escape / szimbolum), { }, sima szoveg, sorvege
rtf_token_re=re.compile(r"\\([a-zA-Z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-fA-F]{2})|\\(.)|([{}])|([^\\{}\r\n]+)|[\r\n]+",re.S)
# csoportok, amiknek a tartalma nem szoveg (a \* -gal jelolteken kivul)
rtf_skip_groups={'fonttbl','colortbl','stylesheet','info','pict','object','objdata','header','headerl','headerr',
    'headerf','footer','footerl','footerr','footerf','listtable','listoverridetable','rsidtbl','generator',
    'themedata','colorschememapping','datastore','latentstyles','lsdlockedexcept','xmlnstbl','fldinst','shprslt','sp','sn','sv'}
# \* -os csoportok, amiknek a szovege a dokumentum resze: szovegdobozok ({\shp{\*\shpinst ...{\shptxt ...}}})
# es regi rajzobjektumok ({\*\do ...{\dptxbxtext ...}}); a \shprslt masolatot (ugyanaz a szoveg) kihagyjuk
# a labjegyzet is latszik, akar \* -gal, akar anelkul all
rtf_transparent_groups={'shpinst','do','footnote'}
# \fcharsetN -> kodlap a fontonkenti \'xx dekodolashoz (a tobbi, pl. 1 = default, 2 = symbol: a dokumentum kodlapja)
# (a mac_* nevek egy resze a codec_aliases-ban van)
rtf_fcharset_cp={0:'cp1252',77:'mac-roman',78:'mac_japanese',79:'mac_chinesetrad',80:'mac_korean',81:'mac_arabic',82:'mac_hebrew',
    83:'mac-greek',84:'mac-cyrillic',85:'mac_chinesesimp',86:'mac_rumanian',87:'mac_ukrainian',88:'mac_thai',89:'mac_ce',
    128:'cp932',129:'cp949',130:'johab',134:'gbk',136:'big5',161:'cp1253',
    162:'cp1254',163:'cp1258',177:'cp1255',178:'cp1256',186:'cp1257',204:'cp1251',222:'cp874',238:'cp1250',
    254:'cp437',255:'cp850'}
rtf_font_re=re.compile(r"\\f(\d+)(?![0-9])")
# nevesitett irasjelek es szokozok (ha eldobnank, a szomszedos szavak osszetapadnanak)
rtf_special_words={'par':'\n','line':'\n','row':'\n','sect':'\n','page':'\n','tab':'\t','cell':'\t',
    'emdash':'\u2014','endash':'\u2013','bullet':'\u2022','lquote':'\u2018','rquote':'\u2019',
    'ldblquote':'\u201c','rdblquote':'\u201d','emspace':' ','enspace':' ','qmspace':' '}
rtf_special_syms={'\\':'\\','{':'{','}':'}','~':'\xa0','_':'-','\r':'\n','\n':'\n'}  # a \- (felteteles kotojel) eldobando

def rtf_font_codepages(text):
  # {\fonttbl{\f0\froman\fcharset238 Times New Roman;}...} -> {'0':'cp1250',...}
  m=re.search(r"\{\s*\\fonttbl",text)
  if not m: return {}
  depth=0; end=len(text)
  for b in re.finditer(r"\\[\\{}]|[{}]",text[m.start():m.start()+1000000]):
    if b.group()=='{': depth+=1
    elif b.group()=='}':
      depth-=1
      if depth==0: end=m.start()+b.end(); break
  tbl=text[m.start():end]; fonts={}
  starts=list(rtf_font_re.finditer(tbl))
  for i,f in enumerate(starts):
    seg=tbl[f.end():starts[i+1].start() if i+1<len(starts) else len(tbl)]
    c=re.search(r"\\fcharset(\d{1,10})(?!\d)",seg)  # az int() tobb ezer szamjegyre kivetelt dob (python 3.11+)
    if c and int(c.group(1)) in rtf_fcharset_cp: fonts[f.group(1)]=rtf_fcharset_cp[int(c.group(1))]
  return fonts

def rtf_fallback_text(text,encoding="cp1252"):
  # durva RTF -> szoveg, ha a striprtf nincs telepitve vagy kivetelt dob: a nem-szoveg csoportokat kihagyja,
  # a \'xx escape-eket a font \fcharset-je (ha nincs: az encoding) szerint, a \uN-eket unicode-kent dekodolja,
  # a vezerloszavakat eldobja. A lablegyzeteket (a striprtf-fel ellentetben) megtartja.
  fonts=rtf_font_codepages(text)
  out=[]; hexes=[]; skip=False; stack=[]; group_start=False; star=False; ucskip=1; curskip=0
  font=deff=None
  depth=0; in_document=False  # a dokumentum (a legkulso csoport) bezarasa utan vege, mint a striprtf-ben
  pos=0; n=len(text)
  while pos<n:
    m=rtf_token_re.match(text,pos)
    if not m: break  # pl. a text vegen egy magaban allo backslash
    pos=m.end()
    word,arg,hx,sym,brace,txt=m.groups()
    if hexes and not hx:
      out.append(bytes.fromhex(''.join(hexes)).decode(fonts.get(font,encoding),'ignore')); hexes=[]
    if not (word or hx or sym or brace or txt): continue  # sorvege: nem szamit, a {\n\*\szo is a csoport eleje
    after_star,star=star,False
    if curskip:
      if brace: curskip=0  # a csoporthatar veget vet a helyettesito karakterek kihagyasanak
      elif txt:
        nskip=min(curskip,len(txt)); curskip-=nskip; txt=txt[nskip:]
      elif word or sym or hx:
        curskip-=1  # egy vezerloszo / escape egy helyettesito karakter
        if word=='bin' and arg: pos+=max(0,int(arg))  # a binaris adattal egyutt is csak egy
        continue
    if brace=='{':
      stack.append((skip,ucskip,font)); group_start=True; depth+=1; in_document=True; continue
    if brace=='}':
      if stack: skip,ucskip,font=stack.pop()
      depth-=1
      if in_document and depth<=0: break  # a zaro } utani resz nem a dokumentum resze (pl. a TNEF RTF vegi NUL bajtja)
      group_start=False; continue
    first,group_start=group_start,False
    if word:
      if word=='bin' and arg:
        pos+=max(0,int(arg)); continue  # \binN: N byte binaris adat (barmi lehet benne, kapcsos zarojel is)
      if after_star and word in rtf_transparent_groups:
        skip=stack[-1][0] if stack else False  # a \* visszavonasa: csak akkor rejtett, ha a szulo csoport is az
      elif word in rtf_skip_groups: skip=True  # nem csak a csoport elejen: {\object\objw1\*\objdata ...}, { \fonttbl ...}
      elif word=='f' and arg: font=arg
      elif word=='deff' and arg: deff=font=arg
      elif word=='plain': font=deff
      elif skip: pass
      elif word in rtf_special_words: out.append(rtf_special_words[word])
      elif word=='uc' and arg: ucskip=max(0,int(arg))
      elif word=='u' and arg:
        c=int(arg); c=c+0x10000 if c<0 else c  # a szabvany szerint elojeles 16 bites szam
        out.append(chr(c) if 0<=c<=0x10FFFF else "\ufffd"); curskip=ucskip  # tartomanyon kivul (pl. \u9999999999): ne dobjon kivetelt
    elif sym:
      if sym=='*' and first: skip=True; star=True; group_start=True  # a kovetkezo szo meg a csoport "elso" szava
        # (a csoport kozepen nem rejt: \b\*\cs121 szoveg)
      elif not skip and sym in rtf_special_syms: out.append(rtf_special_syms[sym])
    elif hx:
      if not skip: hexes.append(hx)
    elif txt and not skip:
      out.append(txt)
  if hexes: out.append(bytes.fromhex(''.join(hexes)).decode(fonts.get(font,encoding),'ignore'))
  return ''.join(out)

def fix_surrogates(s):
  # a \uN parokbol (emoji) kulon chr()-rel keletkezett surrogate-ok osszevonasa, a parositatlanok U+FFFD-re,
  # kulonben a kesobbi .encode("utf-8") kivetelt dob
  try: s.encode("utf-8"); return s
  except UnicodeEncodeError: return s.encode("utf-16-le","surrogatepass").decode("utf-16-le","replace")

def rtf_to_text_safe(text,encoding="cp1252"):
  # striprtf, ha van es nem dob kivetelt (pl. nem letezo codec, lezaratlan csoport...), kulonben a durva kinyero
  if rtf_support:
    try: return fix_surrogates(rtf_to_text(text,encoding=encoding,errors="ignore"))
    except Exception: pass
  return fix_surrogates(rtf_fallback_text(text,encoding))


def parse_htmlhead(data,charset=None):
  for ret in data.split(b'<'):
    tag=ret.split(b'>')[0].lower()
    if tag.startswith(b'meta'):
      m=re.search(rb'charset\s*=',tag)
      if m:
#        print(tag)
        cs=""
        for c in tag[m.end():]:
          if c<=32: continue  # whitespace
          if c==34 or c==39:  # idezojelek
            if cs: break
            continue
          if not c in b'_-0123456789abcdefghijklmnopqrstuvwxyz': break
          cs+=chr(c)
#        print('CHARSET='+cs)
        if cs: return cs
  return charset  # nincs, vagy ures / sablonos (charset="{{cs}}"): marad a MIME charset


TAG_NAME_LEAD=bytes(range(33))+b'/'            # a tag neve elott atugrott karakterek (whitespace, a zaro tag '/' jele)
TAG_NAME_REST_RE=re.compile(rb'[^\x00-\x20/]*')  # a nev tovabbi resze: a HTML5 tokenizer szerint whitespace-ig, '/'-ig vagy a tag vegeig tart

# a tag-bol kiparsoljuk a tag nevet, es hogy milyen:  -1=endtag 0=selfclosing 1=nyito
def tag_type(tag):
    if tag[:1]==b'!': return 0,'!' # special
    if tag[:1]==b'?': return 0,'?' # special
    name=''
    closing=False
    odd=False
    for c in tag:
        if c==47:  # /
            if name: break # <br/>
            closing=True   # a tag neve elott van a /
            continue
        if c<=32:  # whitespace
            if not name: continue # a tag neve elotti whitespace
            break # done
        if c<97 or c>122: odd=True; break  # csak betuk: a szamjegyek szandekosan kimaradnak (h1..h6 -> 'h', igy egyben ellenorizheto)
        name+=chr(c)
    if odd and name:
        # a betuk utan nem er veget a nev: <style="x">, <br<br>, <p-p>, <o:p>, <u1:p>, <h7>. A bongeszonek ez nem a betukbol allo tag, hanem
        # egy masik, ismeretlen (soron beluli) elem, ezert a teljes nevet adjuk vissza: kulonben a <style="..."> a (nem letezo) </style>-ig
        # elnyelne a level lathato szoveget, a <br<br> pedig sort torne. Kivetel: h1..h6 -> 'h'.
        rest=tag.lstrip(TAG_NAME_LEAD)[len(name):]
        if not (name=='h' and rest[:1] in b'123456' and rest[1:2] in (b'',b' ',b'/',b'\t',b'\n',b'\r',b'\x0c')):
            name+=TAG_NAME_REST_RE.match(rest).group().decode('latin1')
#    print(name)
    if name in ['br','area','base','meta','col','embed','hr','img','input','link','param','source','track','wbr']: return 0,name # self-closing tags
    if closing: return -1,name
    if tag[-1:]==b'/': return 0,name
    return 1,name


# A tag vegenek keresese a HTML5 tokenizer szerint (https://html.spec.whatwg.org/#tokenization), egyszerusitve:
#  - whitespace: tab, LF, FF, CR, szokoz
#  - a tag neve es az attributumok neve whitespace-ig, '/'-ig vagy '>'-ig tart: a bennuk levo '=' es idezojel nem nyit
#    semmit (pl. <id="x> az elso '>'-nel zar)
#  - az attributum neve utan (whitespace utan is) '=', majd whitespace utan az ertek: "idezett", 'idezett' vagy idezojel
#    nelkuli (ez whitespace-ig vagy '>'-ig tart, a benne levo '=' es idezojel sem nyit semmit: a=b=">" az elso '>'-nel zar)
#  - lezaratlan idezet vagy '>' hianya eseten a data vegeig
# Igy a tag sehol sem tart tovabb, mint a bongeszokben: nem rejtunk el a szuro elol olyan szoveget, amit a level olvasoja
# lat. A <!...>, <?...> es a </ + nem betu (bogus comment) mindig az elso '>'-ig tart, ezt a html2text kulon kezeli.
# TAG_END_RE a regex valtozat (CPythonban ez a gyorsabb); a html2text ciklusa ugyanez byte-onkent: PyPy-ban az a gyorsabb,
# es debug modban is az fut, mert az a hibas helyen allo idezojelekre warning-ot ir.
TAG_END_USE_RE=sys.implementation.name!='pypy'
TAG_END_RE=re.compile(rb'''
  [^\t\n\f\r />]*                                        # a tag neve
  (?: [\t\n\f\r /]+                                      # whitespace, '/'
    | [^\t\n\f\r />][^\t\n\f\r />=]*                     # attributum neve (az elso karaktere '=' is lehet)
      (?: [\t\n\f\r ]*=[\t\n\f\r ]*                      # '=' (korulotte whitespace)
          (?: "[^"]*"? | '[^']*'? | [^\t\n\f\r >]* )    # ertek: idezett (lezaratlan: a data vegeig) vagy idezojel nelkuli
      )?
  )*
  >?''', re.X)

# soron beluli (phrasing) tagek, amik nem torik meg a szot (a html2text nem tesz szokozt a helyukre): szovegszintu jelolok,
# sub/sup, a nulla szelessegu wbr, a (gyakran 1px-es, szo kozepebe szurt) img, es a kommentek / <?..?> ('!', '?')
PRE_TAGS={'pre','textarea','listing','xmp'}  # whitespace-megorzo elemek: bennuk a sorveg sortores (DSN "Original message headers" <pre> blokk)
# Sortoresek a bongeszo (innerText) szerint: a <br> mindig egy sortores (tobb <br> tobb ures sor), a blokk-elemek nyito es zaro tagje
# blokkhatar, ami egy sortores, a <p>-e ketto (ures sor), de az egymas melletti blokkhatarok nem adodnak ossze (a legnagyobb szamit:
# </p><p> = egy ures sor, <p></p> nem ad plusz sort, </pre><pre> egy sortores), a <br> viszont a blokkhatarhoz hozzaadodik
# (<p>a<br></p><p>b</p> = 3 sortores). A td/th es minden mas nem-inline tag szokoz. A <p>-t a legtobb blokk-elem nyito tagja
# implicit lezarja (P_CLOSERS, a HTML parser szabalya): <p>a<div>b</div>c = a, ures sor, b, sortores, c.
# Nem kovetett parser-trukkok: a tablazaton kivuli tr/td/tbody/caption tagokat a bongeszo eldobja (itt blokkhatar / szokoz marad),
# a textarea es a lezart details tartalmat nem mutatja (itt megmarad, a szuronek kell).
BLOCK_TAGS={'div','tr','table','thead','tbody','tfoot','caption','ul','ol','li','dl','dt','dd','h','blockquote','hr',  # h = h1..h6 (tag_type)
            'address','article','aside','section','header','footer','nav','main','figure','figcaption','form','fieldset','legend','details',
            'summary','center','dir','menu','dialog','hgroup','select','option','optgroup','html','head','body'}|PRE_TAGS
P_CLOSERS=BLOCK_TAGS-{'tr','table','thead','tbody','tfoot','caption','legend','select','option','optgroup','html','head','body','textarea'}|{'table'}
_NL_RE=re.compile(rb' ?(?:(?:<BR>|<P>|<B>) ?)+')  # sortores-jelolok futama (koztuk / korulottuk a whitespace-osszevonas utani egy szokoz)
def _nl_count(m):
    s=m.group()
    return b'\n'*(s.count(b'<BR>')+(2 if b'<P>' in s else 1 if b'<B>' in s else 0))
INLINE_TAGS={'wbr','span','a','b','i','u','em','strong','abbr','font','s','strike','small','big','tt','sub','sup','code','kbd',
    'samp','var','cite','q','dfn','mark','ins','del','bdi','bdo','time','data','label','nobr','acronym','blink','img','!','?',
    'style','script','title','meta','link','base'}  # ezek sosem jelennek meg: vi<style>...</style>agra = viagra
# Az ismert HTML elemek, a tag_type() szerinti nevvel (h = h1..h6). Ami nincs koztuk (<x>, <o:p>, <st1:city>, <u1:p>, sajat elemek, a hibas
# nevu <style="..."> / <br<br>, a </ + nem betu bogus komment), az a bongeszonek ismeretlen, soron beluli elem: nem tor sort es szokozt
# sem tesz. Spamben ezzel tordelik a szavakat (vi<x></x>agra), amit az olvaso egybeirva lat.
HTML_TAGS=set('''a abbr acronym address annotation applet area article aside audio b base basefont bdi bdo bgsound big blink blockquote body br
    button canvas caption center cite code col colgroup data datalist dd del details dfn dialog dir div dl dt em embed fieldset figcaption
    figure font footer form frame frameset h head header hgroup hr html i iframe img input ins kbd label legend li link listing main map mark
    marquee math menu meta meter nav nobr noframes noscript object ol optgroup option output p param picture plaintext pre progress q rp rt
    ruby s samp script section select slot small source span strike strong style sub summary sup svg table tbody td template textarea tfoot
    th thead time title tr track tt u ul var video wbr xmp'''.split())
SPACE_TAGS=HTML_TAGS-INLINE_TAGS  # az ismert, nem soron beluli tagek: ha nem sortorest adnak (td/th, form-vezerlok, rt/rp...), szokoz kerul a helyukre

OPACITY_RE=re.compile(rb'opacity:([0-9]*\.?[0-9]+)(%?)')

# a html2text debug kimeneteben a hosszu (>= 64 karakter) beagyazott base64 adat (data: URI-k: kepek, fontok) roviditese
DEBUG_B64_RE=re.compile(rb'base64,[A-Za-z0-9+/=]{64,}')
def _debug_shorten(b):
    return DEBUG_B64_RE.sub(lambda m: b'base64,{%d bytes base64 data}'%(len(m.group())-7), b) if len(b)>=71 else b

# halvany (opacity < 0.5) szoveg: a spammerek ezzel rejtik el a szurok megtevesztesere betett szoveget. A 0.5 es
# feletti erteket nem vesszuk rejtettnek: az alig halvanyabb (pl. 0.9) szoveg lathato, es eppen a spam fo szovege szokott lenni.
def opacity_hidden(tag):  # csak akkor hivjuk, ha b'opacity:' in tag
    m=OPACITY_RE.findall(tag)
    if not m: return False
    v,pct=m[-1]  # tobb opacity eseten (mint a CSS-ben) az utolso szamit
    v=float(v)
    return (v/100 if pct else v)<0.5

# apro betu (font-size <= 2px) szoveg: szinten rejtes a szurok ellen (<cite style="FONT-SIZE: 0">...). Az utolso font-size szamit;
# a mertekegyseg px-re valtva (pt, pc, em, rem, %), egyseg nelkul csak a 0 szamit (a nem nulla egyseg nelkuli ertek ervenytelen
# CSS, a bongeszo az alapmeretet hasznalja, tehat lathato), ismeretlen egyseg: lathato
FONTSIZE_RE=re.compile(rb'font-size:([0-9]*\.?[0-9]+)([a-z%]*)')
_FONTSIZE_PX={b'px':1.0,b'pt':4/3,b'pc':16.0,b'em':16.0,b'rem':16.0,b'%':0.16}

def font_size_hidden(tag):  # csak akkor hivjuk, ha b'font-size:' in tag
    m=FONTSIZE_RE.findall(tag)
    if not m: return False
    v,unit=m[-1]
    v=float(v)
    if not unit: return v==0
    f=_FONTSIZE_PX.get(unit)
    return f is not None and v*f<=2

# nulla magassagu elem: 0, 0px, 0.0px, 0!important (barmilyen mertekegyseg); a 0.5em nem nulla, a 0% pedig altalaban hatastalan
# (a szulo magassaga nem adott), tehat lathato. Az utolso max-height szamit.
MAXHEIGHT0_RE=re.compile(rb'max-height:0*\.?0+(?![0-9.%])')

def max_height_hidden(tag):  # csak akkor hivjuk, ha b'max-height:' in tag
    return MAXHEIGHT0_RE.match(tag,tag.rfind(b'max-height:')) is not None

# Rejtett elem (display:none, visibility:hidden) teljes tartalmanak kihagyasa, DOM-fa nelkul: a html2text hs listaja csak a rejtett elemen
# belul el, hs[0] maga a rejtett elem, utana a benne nyitott tagek. A rejtett resz vege: a rejtett elem zaro tagje; egy kivul nyitott
# elem zaro tagje (lezaratlan <div> a cellaban); vagy egy olyan nyito tag, ami implicit lezarja (HIDE_ENDERS, a zaro tag elhagyhato).
# Ketes esetben inkabb lathatonak vesszuk: egy atcsuszo rejtett szoveg kisebb baj, mint a szuro elol eltuno lathato szoveg.
# Sortores a rejtett elemeknel (a bongeszo szerint): a display:none elemnek nincs doboza, a tagjei nem tornek sort (vi<div style="display:none">
# x</div>agra = viagra), de a nyitott <p>-t lezarja; minden mas modon rejtett elem (visibility, font-size, opacity...) helyet foglal, tehat tor.
HIDE_ENDERS={'p':P_CLOSERS|{'p'},'td':{'td','th','tr','tbody'},'th':{'td','th','tr','tbody'},'tr':{'tr','tbody'},'li':{'li'}}

def html2text(data,debug=False,colors=None):
  warning=''
  indent=0
  urls=[]

  if debug:
    # colors: a debug kimenet reszeinek jelolese a megjelenito sajat kodjaival (pl. ANSI escape), a tiszta szovegkinyerest
    # (debug=False) nem erinti. Kulcsok: barmelyik tagnev ('script', 'style', 'img'...: annak a nyito / zaro tagje, es a
    # kihagyott blokkoknal - script, style, title, svg, annotation - a blokk tartalma is), es a sajat, '_' kezdetu kulcsok:
    # '_comment' (<!-- -->), '_tag' (a nem nevesitett tagok), '_text' (a tagok kozti szoveg), '_hidden' (a rejtettkent
    # kihagyott szoveg), '_warn' (a <!> | sorok), '_reset' (minden jelolt darab utan es a kimenet elejen). Hianyzo kulcs:
    # az a resz jeloletlen marad.
    colors=colors or {}
    reset=colors.get('_reset',b'')
    def _c(kind,b):
      col=colors.get(kind)
      # tobbsoros darabnal (style / script blokk) minden sor kulon kapja a kodot: a less -R a sor vegen torli a szint
      return col+b.replace(b'\n',reset+b'\n'+col)+reset if col and b else b

  p=data.find(b'<')
  while p>=0 and (p+2>=len(data) or data[p+1] not in b'/!?abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'):
      p=data.find(b'<',p+1)  # mint a kesobbi tag-eknel: a sima '<' a szoveg resze
  if p<0: # not html!?
      return (data,[_c('_text',data)]) if debug else data
  text=[data[:p]] if p>0 else []  # initial text before 1st tag
  tlen=0 #len(data[:p].strip())
  pre=False  # <pre> (PRE_TAGS) belsejeben vagyunk
  hs=[]      # a rejtett elem es a benne nyitott tagek (lasd HIDE_ENDERS), ures: nem vagyunk rejtett reszben
  hbox=False # a rejtett elem helyet foglal (visibility:hidden), tehat a hatarai sortoresek
  plen=0     # a [...] kozott megtartott preheader eddigi hossza
  in_p=False # nyitott <p> (a P_CLOSERS blokk-elemek implicit lezarjak)

  if debug:
      if colors: html=[reset]
      else: html=[] if data[p:p+9]==b'<!DOCTYPE' else [b'<!DOCTYPE HTML>\n']
      html+=[_c('_text',data[:p])]

  while p<len(data):  #for ret in data.split(b'<'):

    # FIND end of tag!
    q=p+1

    if data[p:p+4]==b'<!--':  # comment "tag" - ennek csak --> lehet a vege, addig ignoralni kell mindent!
      q=data.find(b'-->',p)
#      warning+="COMMENT block found: %d-%d\n"%(p,q)
      if q<0:
        q=p+1 # broken...
        warning+="WARN! missing comment end-tag at %d-\n"%(p)

    c=data[p+1:p+2]
    if c==b'!' or c==b'?' or (c==b'/' and not data[p+2:p+3].isalpha()):  # <!...>, <?...>, </ + nem betu: (bogus) comment
      q=data.find(b'>',q)+1 or len(data)                                 # az elso '>'-ig, idezojelektol fuggetlenul
    elif TAG_END_USE_RE and not debug:
      q=TAG_END_RE.match(data,q).end()
    else:  # ugyanaz, mint a TAG_END_RE, byte-onkent
      st=0       # 0: tag neve, 1: attributum neve elott, 2: attributum neve, 3: attributum neve utan, 4: ertek elott, 5: idezojel nelkuli ertek
      ijel=None  # idezett ertekben vagyunk: a nyito idezojel
      while q<len(data):
        c=data[q]
        q+=1
        if ijel:  #  quoted string-en belul vagyunk?
          if c==ijel: ijel=None; st=1  #  idezet vege, johet a kovetkezo attributum
          continue
        if c==62: break     #  >
        ws=c<=32 and (c==32 or c==9 or c==10 or c==13 or c==12)  # a c<=32 elobb: a legtobb byte-nal ez az egy osszehasonlitas eleg
        if (c==34 or c==39) and st!=4: warning+="WARN! %c without = at %d\n"%(c,q)  # idezojel nem ertek elejen: nem nyit idezetet
        if st==0:    # tag neve
          if ws or c==47: st=1
        elif st==1:  # attributum neve elott (whitespace, '/' utan)
          if not (ws or c==47): st=2
        elif st==2:  # attributum neve
          if c==61: st=4
          elif ws: st=3
          elif c==47: st=1
        elif st==3:  # attributum neve utan (whitespace utan)
          if c==61: st=4
          elif c==47: st=1
          elif not ws: st=2
        elif st==4:  # '=' utan, ertek elott
          if c==34 or c==39: ijel=c
          elif not ws: st=5
        elif ws:     # idezojel nelkuli ertek: whitespace-ig ('>'-ig)
          st=1
    # 
    rawtag=data[p+1:q-1] # tag without < >
    tag=rawtag.lower()
    tt,ttag=tag_type(tag)     # tag type,name
    in_block= tt>0 and ttag in ['style','script','title','svg','annotation']   # TODO FIXME: svg kell ide?
    if ttag in PRE_TAGS: pre=tt>0
#    print("TAG:",p,q,tt,ttag,tag) # debug

    # URL kinyerese nyito/selfclosing tagekbol (zaro tag-nek nincs attributuma)
    if tt>=0 and ttag in LINK_ATTRS:
        url=html_extract_attr(rawtag, LINK_ATTRS[ttag])
        if url: urls.append(url)

    if debug:
      if tt<0: indent-=1
      kind='_comment' if data[p:p+4]==b'<!--' else ttag if ttag in colors else '_tag'  # a colors-ban nevesitett tag (script, style, img...) sajat szint kap
      html+=[b'%5d|'%(p)+b' '*max(0,min(64,indent)) + _c(kind,_debug_shorten(data[p:q].replace(b'\n',b' ')))]
      if tt>0: indent+=1

    # FIND next tag:
    p=data.find(b'<',q)
    while True:
#      print(p,in_block,data[p:p+10])
      if p<0 or p+2>=len(data):
        p=len(data) # EOF
        break
      if in_block: # mas parser altal kezelt (js, css, svg stb) blokk veget keressuk, ebben csak a cdata-val kell foglalkozni az endtag-en kivul:
        endtag=bytes('</'+ttag,'ascii')            # ez igy nem szep, es elvileg lefuthat foloslegesen tobbszor is, de gyakorlatilag ez nem jellemzo
        if data[p:p+len(endtag)].lower()==endtag:  #  </ttag>
#          warning+="%s block found: %d-%d\n"%(ttag,q,p)
          break
        if data[p:p+9]==b'<![CDATA[':  # https://stackoverflow.com/questions/2784183/what-does-cdata-in-xml-mean
          pp=data.find(b']]>',p)
          warning+="CDATA block found in %s: %d-%d\n"%(ttag,p,pp)
          if pp>0: p=pp #+3    nem szabad a kovetkezo < jelre mutatnia a p-nek, mert a loop vegen van egy find p+1 es akkor pont atugorja!!!
          else: warning+="WARN! missing CDATA end-tag at %d- (in %s)\n"%(p,ttag)
        #else: warning+="WARN! skip <%c at %d in %s\n"%(c,p,ttag)   # igazabol itt lehet barmi, megengedett...
      else:
        c=data[p+1]
        if c==47 or c==33 or 97<=c<=122 or 65<=c<=90 or c==63: break  #  </ or <! or <tag [a-z,A-Z] or <?xml
        warning+="WARN! skip <%c at %d\n"%(c,p)  # hibas tag formatum!
      p=data.find(b'<',p+1) # skip this < and find next one

    hidden=False  # detect hidden text!
    sub=False     # az elem teljes tartalma rejtett, nem csak a kovetkezo tagig (a font-size nem oroklodik igy: a belso elem felulirhatja; az opacity ovatossagbol nem)
    none=False    # display:none
    nobox=bool(hs) # a tag nem jelenik meg (rejtett reszen belul van, vagy display:none): nem tor sort es nem tesz szokozt
    if tt>=0 and b'style' in tag and not ttag in ('!','?'):
        tag=tag.translate(None,b' \t\n\r\x0b\x0c')  # minden whitespace torlese: display : none, display:\tnone, es a sortoressel szettort stilus is
        none= b'display:none' in tag
        if tt==0: nobox=nobox or none  # void elem (br, hr, img, input...): a stilusa csak onmagara vonatkozik, az utana allo szovegre nem
        else:
          sub= none or b'visibility:hidden' in tag.replace(b'backface-visibility',b'')  # a backface-visibility:hidden nem rejt el semmit
          hidden= sub or (b'font-size:' in tag and font_size_hidden(tag)) or (b'max-height:' in tag and max_height_hidden(tag)) or b'mso-hide:all' in tag or (b'opacity:' in tag and opacity_hidden(tag))
    if hs:
        if tt>0:
            if ttag in HIDE_ENDERS.get(hs[0],()) and not ('table' in hs or 'ul' in hs or 'ol' in hs): hs=[]; nobox=False  # implicit lezaras
            elif in_p and hs[0] in ('span','label') and ttag in HIDE_ENDERS['p']: hs=[]; nobox=False  # <p><span rejtett>x<p>: a <p>-vel egyutt a span is lezarul
            elif len(hs)<200: hs.append(ttag)  # korlat: rosszindulatu, nagyon mely egymasba agyazasnal se legyen negyzetes
        elif tt<0:
            if ttag in hs:
                while hs.pop()!=ttag: pass  # a benne lezaratlanul maradt tagekkel egyutt
                if not hs: nobox=not hbox   # a rejtett elem sajat zaro tagje
            elif hs[0] in INLINE_TAGS or not (ttag in INLINE_TAGS or ttag=='p'): hs=[]; nobox=False  # kivul nyitott elem zarodik (blokkot a </b>, </p> nem zar le)
    if sub and not hs: hs=[ttag]; hbox=not none; nobox=none
    if hs: hidden= hs[0] not in ('table','tbody','tr') or 'td' in hs or 'th' in hs  # a cellan kivuli szoveget a bongeszo kiemeli a tablazatbol: lathato

    if debug:
      html+=[_c(ttag if in_block and ttag in colors else '_hidden' if hidden else '_text',_debug_shorten(data[q:p].rstrip()))+b'\n']
      if warning: html+=[_c('_warn',b' <!> |' + warning.encode("utf-8",errors="ignore"))]  # beirjuk a sorok koze inkabb!
      warning=""

    if in_block:
#      print("Skipping %s block at %d-%d, size=%d"%(ttag,q,p,p-q))  # debug
      if p>=len(data): warning+="WARN! non-closed tag %s at %d-\n"%(ttag,q)  # EOF, tehat nincs meg az endtag!
      continue

    txt=data[q:p]
#    print(q,p,tt,ttag,txt) # debug

    if nobox:
        if in_p and tt>=0 and ttag in HIDE_ENDERS['p']: text+=[b'<P>']; in_p=False  # a nem latszo blokk is lezarja a nyitott <p>-t
        elif not hs and tt<0 and plen and tlen==0 and not ttag in INLINE_TAGS: text+=[b'<B>']  # a [preheader] blokk utan uj sor
    elif ttag=='br': text+=[b'<BR>']  # sortores (a </br>-t a HTML5 is <br>-kent ertelmezi)
    elif ttag=='p': text+=[b'<P>']; in_p=tt>0  # bekezdeshatar: ures sor (a zaro </p> es az implicit lezaras <p>a<p>b is)
    elif ttag in BLOCK_TAGS:
        if in_p and tt>=0 and ttag in P_CLOSERS: text+=[b'<P>']; in_p=False  # a nyito blokk-tag implicit lezarja a <p>-t
        else: text+=[b'<B>']  # blokkhatar: sortores
    else:
        # inline (phrasing) elemek, a kommentek es az ismeretlen tagek nem torik meg a szot: vi<!-- x -->agra = viagra, acco<wbr>unt,
        # acco<img src=1px>unt, x<sup>2</sup>, vi<x></x>agra, Buda<o:p></o:p>pest; a tobbi ismert tag (cellak, form-vezerlok, ruby rt/rp...) szokozt tesz
        if ttag in SPACE_TAGS: text+=[b' ']

    if hidden:
            if b'signedadaptivecard' in tag: continue # ms teams hidden base64 data!!!
#            if b'display:none' in tag and len(text.strip())==0:
            if hs and tlen==0 and plen+len(txt)<=2000:  # a hosszu toltelekszoveg nem preheader
                if len(txt.strip())>=3: plen+=len(txt); text+=[b'['+txt+b'] '] # preview header  https://responsivehtmlemail.com/html-email-preheader-text/
#            else:
#                if len(txt.strip())>=3: text+=[b'{{'+txt+b'}}'] # hidden text
            continue

    if pre:  # a sorvegek sortoresek; a nyito tag utani elso sorveg a HTML szerint nem szamit
        if tt>0 and ttag in PRE_TAGS: txt=txt[2:] if txt[:2]==b'\r\n' else txt[1:] if txt[:1]==b'\n' else txt
        txt=txt.replace(b'\n',b'<BR>')
    text+=[txt]
    tlen+=len(txt.strip())

  if debug and warning: html+=[_c('_warn',b' <!> |' + warning.encode("utf-8",errors="ignore"))]  # beirjuk a sorok koze inkabb!

  text=b''.join(text)
  text=b' '.join(text.split())  # remove redundant spaces
  text=_NL_RE.sub(_nl_count,text).strip()  # a sortores-jelolok -> \n (lasd BLOCK_TAGS), a szoveg elejen / vegen nincs sortores

  urls=list(dict.fromkeys(urls))  # sorrend-megorzo dedup az URL listan
#  for url in urls: text+=b'\nURL: '+url[:128].encode("utf-8")
  if debug:
    for url in urls: html+=[b'\nURL: '+url[:128].encode("utf-8")]

  if debug: return text, html
  return text


# nev, parameterek (idezojelben kettospont is lehet: ALTREP="cid:..."), ertek
ICS_PROP_RE=re.compile(rb'([A-Za-z][-\w]*)((?:;[^:;"]*(?:"[^"]*"[^:;"]*)*)*):(.*)',re.S)

def parse_ics(data):
    def unescape(text):
        # Egy menet: a feloldott backslash mar ne nyisson ujabb escape-et.
        return re.sub(rb'\\([\\,;nN])', lambda m: b'\n' if m[1] in (b'n',b'N') else m[1], text)

    summary=b''
    alarm=False
    for line in re.sub(rb'\r?\n[ \t]',b'',data).split(b'\n'):  # a hajtott sorok osszefuzese (a sor vegi szokoz a szoveg resze)
        m=ICS_PROP_RE.match(line.rstrip())
        if not m: continue  # hibas, kettospont nelkuli naptarmezo
        name,par,val=m.groups()
        if name in (b'BEGIN',b'END'): alarm=name==b'BEGIN' and val==b'VALARM'
        elif alarm: continue  # az emlekezteto leirasa ("Reminder") nem kell
        elif name==b'DESCRIPTION' or (name==b'X-ALT-DESC' and par==b';FMTTYPE=text/html'):  # DESCRIPTION;LANGUAGE=hu-HU:Kedves Endre\,\n\n\nSzeretettel
            val=unescape(val)
            if name!=b'DESCRIPTION': val=html2text(val)
            if val.strip(): return val
        elif name==b'SUMMARY' and not summary: summary=unescape(val)
    return summary  # nincs (vagy ures) leiras, pl. "Elfogadva: ertekezlet" valasz


def parse_docx(data):   # if ctyp=="application/vnd.openxmlformats-officedocument.wordprocessingml.document" or fnev.endswith(".docx"):
    try:
        zipf=zipfile.ZipFile(io.BytesIO(data))
        xml=zipf.open('word/document.xml').read(8*1024*1024)  # zip bomba ellen: a deklaralt merettol fuggetlenul max ennyi byte
        s=b''
        for ret in xml.split(b'<'):
            try:
                tag,txt=ret.split(b'>',1)
                tag1=tag.split()[0]
            except (ValueError,IndexError):  # nincs '>' / ures tag
                continue
            if tag1==b'w:t':
                s+=txt
            elif tag1.rstrip(b'/') in [b'w:tab',b'w:br',b'w:cr',b'w:p']:
                s+=b'\n'
        return s
    except Exception as e:
        return repr(e).encode()

def is_utf8(s):
#    s=[c for c in s if c>=128] # only non-ascii bytes
#    if len(s)<2: return False
    lengths=[ 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,   0, 0, 0, 0, 0, 0, 0, 0,   2, 2, 2, 2,   3, 3, 4, 0 ]
    ok=0
    bad=0
    e=0
    for a in s:
      l=lengths[a>>3]
#      print(a,l,e)
      if l==0:  # non-first utf8 byte!
        if e>0: # we need 'e' extra bytes, it's ok then
          e-=1
          ok+=1
        else:
          bad+=1
      else:
        bad+=e  # ha e>0, akkor hianyzik 'e' darab extra byte meg, es ujra start-byte (vagy ascii) jott!!
        e=l-1

    if e>0: bad+=e # hianyzik par byte...
#    print(ok,bad)
    return ok>4*bad # ha bad==0 akkor ok==1 is eleg!


def decode_payload(data,ctyp="text/html",charset=None):

    bom=False
    for b,cs in BOMS:  # BOM eseten az donti el a kodlapot (mint a bongeszokben), magat a BOM-ot levagjuk
        if data.startswith(b): data=data[len(b):]; charset=cs; bom=True; break

    mime_charset=charset  # a html <meta> felulirhatja (parse_htmlhead), a safe_decode-nak hintkent kell
    ldata=data.lower()
    if ctyp=="text/calendar" or ctyp=="application/ics":
        data=parse_ics(data)
    elif ctyp=="application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        data=parse_docx(data)
        charset="utf-8"
    elif ctyp=="application/ms-tnef":
#        print("###### Parse TNEF ######")
        tnefobj = parse_tnef_body(data)
        if tnefobj and tnefobj['htmlbody']:
            data=html2text(tnefobj['htmlbody'].encode("utf-8"))   # a tnef_mini mar dekodolta (str)
            charset="utf-8"
        elif tnefobj and tnefobj['rtfbody']:
            try:
                cp=parse_rtfhead(tnefobj['rtfbody'],tnefobj['codepage'])
                rtf_text=tnefobj['rtfbody'].decode(cp,"mixed")
                data=rtf_to_text_safe(rtf_text,rtf_hex_encoding(cp)).encode("utf-8")  # striprtf, vagy ha az nincs / hibazik, a durva kinyero
                charset="utf-8"
            except Exception:
                pass  # marad az eredeti (nyers tnef) data, legalabb nem hasal el
        else: data=b''  # nincs benne torzs (csak melleklet) vagy hibas: a nyers binaris ne szoritsa ki a level szoveget
    elif ctyp=="text/html" or ctyp=="text/xml" or ((ctyp!="text/plain" or b'</head>' in ldata or b'</br>' in ldata) and b'<' in ldata and (ldata.find(b'<body')>=0 or ldata.find(b'<img ')>=0 or ldata.find(b'<style')>=0 or ldata.find(b'<br>')>=0 or ldata.find(b'<center>')>=0 or ldata.find(b'<a href')>=0)):
        p=ldata.find(b'<body')
        if p<0: p=ldata.rfind(b'>',0,512)+1  # nincs <body>: a meta szinte mindig az elso 512 byte-ban van, csak ott keressuk (egesz tagokban)
        if p>0 and not bom: charset=parse_htmlhead(data[:p],charset) # parse charset override from <head> (BOM eseten az dont)
        if charset and not ascii_compatible(charset_name(charset)):  # iso-2022-* (japan/koreai, 7 bites, ESC-el), utf-16/32, utf-7, hz: a html parser nem birja :)
            data=safe_decode(data,charset_name(charset)).encode("utf-8")  # mixed: a kosza 8 bites byte-ok (pl. latin1 lablec) megmaradnak, mint a text/plain agban
            charset="utf-8"
        data=html2text(data)     # binary version!

    charset=charset_name(charset or "iso8859-1")
    if ctyp in ("application/rtf","text/rtf"):
      charset=parse_rtfhead(data,charset)  # az RTF sajat \ansicpg-je elsobbseget kap a MIME charset-tel szemben

    # elobb strict utf-8 (gyakran utf-8 a szoveg mas charset cimkevel), ha nem az: a deklaralt kodlap mixed modban.
    # Nem ASCII-kompatibilis kodlapnal (utf-16/32, utf-7, iso-2022-jp, hz) nincs utf-8 proba, ott a 7 bites byte-sor tevesen atmenne
    u=decode_utf8_cesu(data) if ascii_compatible(charset) else None  # szigoru utf-8 (CESU-8 parokkal is)
    data=u if u is not None else safe_decode(data,charset,hint=mime_charset)  # latin1/2 + utf-8 keverek, ismeretlen kodlap: lasd safe_decode

    # ezt mar a dekodolas utan kell :(
    if ctyp in ("application/rtf","text/rtf"):
        data=rtf_to_text_safe(data,rtf_hex_encoding(charset)) # remove RTF markup (striprtf, ha hibazik: durva kinyero)
    else:
        data=unescape(data)  # fix &gt; etc

    return fix_chars(data)


# A multipart/mixed tagjai nem egymas valtozatai (mint az alternative-nal): a kesobbi szoveg altalaban alairas, levelezolista-lablec, reklam.
# A related (1. tag: a level, utana a beagyazott kepek stb) es a signed (2. tag: a digitalis alairas) is ilyen: ott is az elso tag a level.
# Ezert az elso szoveget csak akkor valtja le, ha legalabb 2x olyan hosszu (pl. "szamla mellekelve" utan maga a level), es sima
# szovegnel legalabb ennyi karakter (a lablecek rovid uzenetnel a 2x-es hatart is atlepik, de 500-nal rovidebbek).
# Sima szoveg utan a HTML itt is elsobbseget kap, akkor is, ha rovidebb: ez tobbnyire hibasan mixed-nek jelolt alternative.
# A naptar (ics) szovegere is ez a szabaly: tobbnyire a level masolata, vagy csak az esemeny cime, ne irja felul a rovid valaszt.
MIXED_MIN=500

def mixed_siblings(a,b):  # a ket levelresz (utvonal: szintenkent szulo tipusa, sorszam, sajat tipus) egy mixed-szeru multipart kulon tagjaiban van?
    for x,y in zip(a,b):
        if x[1]!=y[1]: # itt valik el a ket ag. A csatolt level (message/*) nem ilyen: hibaertesites, spamassassin utan az eredeti level a fontos
            return y[0] not in ("multipart/alternative","multipart/report") and not y[2].startswith("message/")
    return False


def eml2str(msg,ds2=False):
  msg=parse_eml(msg,decode='lazy')  # csak a szovegkent felhasznalt reszek body-ja dekodolodik

  subject=None
  if ds2: # extract subject
    for h in msg["headers"]:
      try:
        hh=h.split(b':',1)
        if hh[0].lower()==b'subject':
          subject=remove_spamtag(hdrdecode4(hh[1]))
          # tobb Subject eseten az elso nem ures nyer: a levelezok es a legtobb parser is az elsot mutatja, a szuro is azt lassa.
          # (Az utolso sokszor ures, azzal a targy el is veszne.) Ha mind ures, marad az utolso, mint eddig.
          if subject.strip(): break
      except Exception: pass

  def walk(eml,path=()):
    if eml["parts"]:
        for i,p in enumerate(eml["parts"]): yield from walk(p,path+((eml["ctyp"],i,p["ctyp"]),))
    else: yield eml,path

  text=""
  tpath=()  # a text-et ado resz utvonala
  thtml=False # es html-e
  attach=[]   # a csatolt szoveges reszek
  for p,path in walk(msg):
    ctyp0=p["ctyp"]
    fix_type(p)
    ctyp=p["ctyp"]
    disp=p["disp"]
    charset=p["charset"]
    fnev=p["name"]
#    print((ctyp,charset,disp,fnev))
    if (ctyp.split('/')[0]=="text" and disp!="attachment") or ctyp=="application/ics" or (ctyp=="application/ms-tnef" and tnef_support) or (ctyp=="application/rtf" and (ctyp0==ctyp or disp!="attachment")):
        # az atirt tipusu (.doc) RTF csatolmany nem: tobbnyire kartevo, a csali szovege kiszoritana a levelet
        data=text_payload(p)
        ctyp=p["ctyp"]  # a base64 alatt PDF / RTF is lehetett
        if data is None or ctyp=="application/pdf": continue
        data=decode_payload(data,ctyp,charset)
#        if not text or len(data)>20: text=data # a kesobbi szoveg vszinu jobb (html>text, delivery hibak utan csatolva az eredeti level, elol a spamassassin fejlece stb)
        html=ctyp in ["text/html","application/ms-tnef"]
        if text.strip() and (thtml or not html) and (ctyp in ("text/calendar","application/ics") or mixed_siblings(tpath,path)):
            n=len(data.strip())
            better=n>=2*len(text.strip()) and (html or n>=MIXED_MIN)
        else:
            better=not text or (html and len(data)>20) or len(data)>len(text)//2
            # a betu es szam nelkuli (csak &nbsp;, kep) HTML ne irja felul a jo szoveget. A nagyon rovid viszont igen: az a valodi szoveg
            if better and html and text.strip() and not any(c.isalnum() for c in data): better=False
        if better or text.startswith("Spam detection software,"): text=data; tpath=path; thtml=html
        if html and len(text)>200: break
    elif ctyp.startswith("text/"): attach.append(p)
  # a levelnek nincs szovege: az elso (nem ures) szoveges csatolmany az
  for p in attach:
    if text.strip(): break
    data=text_payload(p)
    if data is not None and p["ctyp"].startswith("text/"): text=decode_payload(data,p["ctyp"],p["charset"])  # a base64 alatt PDF / RTF is lehetett
  return (subject,text) if subject else text


def get_mimedata(eml,colors=None):
    mimeinfo=["RAW message: %d bytes"%(len(eml))]
    mimedata=[eml]
    msg=parse_eml(eml,decode=True)
    def walker(msg,level=0):
#        print(" "*(level*3), msg.is_multipart(), msg.get_content_type(), msg.get_content_charset(), msg.is_attachment(), msg.get_filename())
#        s=" "*(level*3) + "Multi:"+str(msg.is_multipart())+"  "+str(msg.get_content_type())
        pay=text_payload(msg)  # a ctyp-ot is javithatja
        ctyp=msg["ctyp"]
        cset=msg["charset"]
        s=" "*(level*3) + str(ctyp) # + str(msg.is_multipart())
        if cset: s+="["+str(cset)+"]"
        #raw=msg.as_bytes()
        raw=msg["raw"] # tupple of start-end position
        raw=eml[raw[0]:raw[1]]
        s+=" (%d) "%(len(raw))
        html=None
        if pay:
            s+="%d"%(len(pay))
            if ctyp.startswith("text/") or ctyp=="application/ics" or (ctyp=="application/ms-tnef" and tnef_support) or ctyp=="application/rtf" or ctyp=="application/vnd.openxmlformats-officedocument.wordprocessingml.document":
                html=decode_payload(pay,ctyp,cset) # ez meg a prettify elott kell, mert az elbassza a whitespacet...
                if ctyp=="text/html" or ctyp=="text/xml":
                    # felesleges szokozok ki, az ures sorokbol legfeljebb egy marad egymas utan (a tagolashoz kell, de a 20-30 ures sor zavaro)
                    lines=[]
                    for l in (" ".join(s.split()) for s in html.splitlines()):
                        if l or (lines and lines[-1]): lines.append(l)
                    while lines and not lines[-1]: lines.pop()
                    html="\n".join(lines)
                    dtext,dhtml=html2text(pay,debug=True,colors=colors)  # html prettify :)
                    pay=b''.join(dhtml)
                    if cset: pay=safe_decode(pay,charset_name(cset)).encode("utf-8")  # a nyers (pl. latin2) byte-ok helyett utf-8, hogy a nezo ekezetesen mutassa
        mimeinfo.append(s)

        # Attachment file:
        if msg["name"]:
            mimedata.append(raw)
            s=" "*(level*3+3)
            if msg["disp"]: s+=msg["disp"]+": "  # "Attach: " if msg.is_attachment() else "Inline: "
            s+=msg["name"]
            mimeinfo.append(s)
        mimedata.append(pay if pay else raw)

        # HTML: add Extracted text
        if html:
            pay2=html.encode("utf-8",errors='xmlcharrefreplace')
            if pay!=pay2:
                mimedata.append(pay2)
                mimeinfo.append(" "*(level*3+3)+"Extracted text: "+str(len(html))+"/"+str(len(pay2)))

#        for subpart in msg.iter_parts():  # policy=email.policy.default
#            walker(subpart,level+1)
        if msg["parts"]: #        msg.is_multipart():
            for subpart in msg["parts"]: #msg.get_payload():  # az iter_parts() bugos, csak multipartra jo, message/rfc-re NEM!!!
                walker(subpart,level+1)

#        if msg.is_multipart():
#            for subpart in msg.get_payload(): # policy=email.policy.compat32
#                walker(subpart,level+1)
    walker(msg)
    return mimeinfo,mimedata


#TAG_RE1 = re.compile(r'<[^>]+>')
#TAG_RE2 = re.compile(r'\[[^[]+\]')
TAG_RE3 = re.compile(r'https? ?: ?//[-._a-zA-Z0-9/?&=#@]*')
TAG_RE4 = re.compile(r'[-+_$=_.A-Za-z0-9]*@[-.a-z0-9]*\.[a-z][a-z][a-z]*')
TAG_RE5 = re.compile(r'[1-9][-.,:/0-9 ]+[0-9]')
TAG_RE6 = re.compile(r'[a-zA-Z][a-zA-Z][-.0-9a-zA-Z]*\.hu')

#TAG_RE6 = re.compile(r'[-0-9a-z][-0-9a-z][-0-9a-z]*\.[-0-9a-z][-0-9a-z][-0-9a-z]*\.[-0-9a-z][-0-9a-z][-0-9a-z]?')
#TAG_email=re.compile(r'([A-Za-z0-9]+[.-_])*[A-Za-z0-9]+@[A-Za-z0-9-]+(\.[A-Z|a-z]{2,})+')

def remove_url(text):
    text=TAG_RE3.sub('<URL>', text)
    text=TAG_RE4.sub('<EMAIL>', text)
    text=TAG_RE6.sub('<DOMAIN>', text)
#    text=TAG_RE5.sub('<NUMBER>', text)
    return text

# *****SPAM{15.0}*****
STAG_SA = re.compile(r'\*\*\*\*\*SPAM[{(][0-9][.0-9]*[)}]\*\*\**')

def remove_spamtag(text):
    text=STAG_SA.sub("", text) # Spamassassin
    text=text.replace("*****SPAM*****","").replace("[SPAM]","").replace("[Spam]","") # External
    text=text.replace("[SpaM]","").replace("[E:spam]","").replace("[E:infected]","") # ESETS
    text=text.replace("[K:Spam]","").replace("[K:Phishing]","").replace("[K:Virus]","").replace("[K:Mass]","") # Kaspersky
    text=text.replace("[Outlook levélszemét-bejelentő]","").replace("[Outlook junk mail report]","") # Outlook
    return text

# szo: betuk/szamjegyek (isalnum), es ASCII szamjegy utan a : - / . is (datum, telefonszam, idopont egyben marad)
VOCAB_SPLIT_RE=re.compile(r'((?:[^\W_]+|(?<=[0-9])[:\-/.])+)')

def vocab_split(preview):
    tok=VOCAB_SPLIT_RE.split(preview)  # [elvalaszto, szo, elvalaszto, szo, ...]
    if len(tok)>1 and tok[-1]=='': tok.pop()  # szoval vegzodo szovegnel nincs ures elvalaszto a vegen
    return tok



# parses "Content-*: value; option2=value2" type headers to dict
def parse_ctyp(data,hdr=b'_',ct=None):
    if ct==None: ct={}
#    print(hdr,data)

    p=data.find(b';')
    if p<0: p=len(data)
    v=data[:p].split(None,1)
    ct[hdr]=v[0].strip(b'"\'') if v else b''  # idezojeles tipus: "text/html"
    if len(v)>1 and b'=' in v[1]: p=data.index(v[0])+len(v[0])  # hianyzo pontosvesszo a tipus utan: multipart/mixed boundary="x"

    # parse parameters:
    q=p+1
    ijel=None
    eqsn=False
    name=[]
    value=[]
    while q<len(data):
      c=data[q]
      q+=1
      if ijel:  #  quoted string-en belul vagyunk?
#        if c==62 or c==60: warning+="WARN! %c inside %c at %d\n"%(c,ijel,q) # < vagy > idezojelek kozott, de ez amugy okes
        if c==92 and q<len(data):  # backslash-escape: a kovetkezo karakter szo szerint
            value.append(data[q]); q+=1
        elif c==ijel: ijel=None  #  idezet vege
        else: value.append(c)  #  idezojelen belul kell minden whitespace is...
      elif c==59: #  ;
        if name: ct[bytes(name).lower()]=bytes(value).rstrip()
        name=[]
        value=[]
        eqsn=False
      elif eqsn:  #  after the = character -> value
        # " barhol idezojel, de ' csak az ertek elejen (nem szabvanyos, de elofordul), kulonben
        # elrontana az O'Brien.pdf es az RFC 2231 filename*=UTF-8''... ertekeket (ott soha nem idezojel)
        if c==34 or (c==39 and not value and name and name[-1]!=42): ijel=c
        elif value or c>32: value.append(c)  # skip initial WS
      else:     #  before the = character -> name
        if c==61: #  =
            while name and name[-1]<=32: name.pop()  # az '=' elotti whitespace nem a nev resze
            eqsn=True
        elif name or c>32: name.append(c)
    if name: ct[bytes(name).lower()]=bytes(value).rstrip()
    return ct


# MIME hibak a parse_eml() "_mime_errors" listajaba: (pontszam, indoklas). Ugyanaz a hiba egy levelben csak egyszer szamit,
# kulonben egy sok reszes, de javithato level is elerne az elutasitas hatarat
def mime_error(errors,score,why):
    if errors is not None and (score,why) not in errors: errors.append((score,why))

B64_CHAR_RE=re.compile(rb'[A-Za-z0-9+/]')
NOT_B64_CHAR_RE=re.compile(rb'[^A-Za-z0-9+/]+')

def decode_b64(data,errors=None):
    # a lezaras (=) utan is van adat: a Python ott abbahagyna, az Outlook a '=' jeleket kihagyva, egyben dekodolja
    q=data.find(b'=')
    if q>=0 and B64_CHAR_RE.search(data,q):
        data=data.replace(b'=',b'')
        mime_error(errors,3,"base64: data after the padding")
    try: return a2b_base64(data+b'===')  # hianyzo padding potlasa (a tobblet nem zavar)
    except ValueError:
        mime_error(errors,2,"base64: extra character at the end")
        return a2b_base64(NOT_B64_CHAR_RE.sub(b'',data)[:-1]+b'===')  # egyetlen folos karakter maradt a vegen, az nem ad ki byte-ot

# https://www.w3.org/Protocols/rfc1341/5_Content-Transfer-Encoding.html
def decode_body(data,encoding,binary=True,errors=None):
    try:
        if encoding=='base64': return decode_b64(data,errors)
        # (a hibas 'utf-8' / 'utf8' cimke nem QP: 824 valodi reszbol 1 volt az, azt a text_payload() magatol felismeri)
        if encoding=='quoted-printable':
            if binary: data = data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')   # str-nel ugyanez '\r\n' /
            return a2b_qp(data)
    except Exception as e:
        pass
#        print("PayloadDecodingExc:",repr(e))
#    if not encoding in ['7bit','8bit','binary','utf-8']: print("UnknownEncoding:",encoding)
#    if encoding and not encoding in ['7bit','8bit','binary']: print("UnknownEncoding:",encoding) # The values "8bit", "7bit", and "binary" all imply that NO encoding
    return data


# Hianyzo, hibas vagy tobbszoros Content-Transfer-Encoding: a base64 / QP felismerese magabol a szovegbol. A base64-et csak akkor,
# ha a TELJES szoveg kodolt: a szovegbe masolt tanusitvany, kulcs miatt nem nyul hozza. A szerkezete alapjan ismeri fel,
# az eredmeny binaris is lehet. Egyetlen sor, rovid vagy egyenetlen sorok es csak hexa szamjegyek eseten (kod, hash, kulcs is lehet)
# viszont csak akkor dekodol, ha szoveg jon ki belole. A QP-t lasd a qp_detect()-nel.
B64_START_RE=re.compile(rb'\s*[A-Za-z0-9+/]{24,}={0,2}(?:!?\s|$)')
B64_BREAK_RE=re.compile(rb'!\r?\n[ \t]')  # a regi sendmail igy tordeli a 990 karakternel hosszabb sorokat
NOT_B64_RE=re.compile(rb'[^A-Za-z0-9+/]')
NOT_HEX_RE=re.compile(rb'[^0-9A-Fa-f]')
NOT_TEXT_RE=re.compile(rb'[\x00-\x08\x0b\x0c\x0e-\x1f]')  # dekodolt szovegben a vezerlokarakterek kozul csak TAB, LF, CR lehet
RAW_MAIL_RE=re.compile(rb'=\?[\w-]+\?[bqBQ]\?|\nReceived: |\nReturn-Path: ')  # beagyazott nyers level (pl. visszapattano): csak egy resze QP
PDF_RE=re.compile(rb'\s*%PDF-\d')
RTF_RE=re.compile(rb'\s*\{\\rtf')
PDF_B64_RE=re.compile(rb'\s*JVBERi0')     # ugyanez base64-ben
RTF_B64_RE=re.compile(rb'\s*e1xydG[Y-b]')

# Be nem jelentett (vagy duplan alkalmazott) quoted-printable felismerese.
# Amit egy QP-kodolo garantal: a kimenet 7 bites; az = jel csak =XX (nagybetus hexa) vagy sorvegi lagy sortores; a szoveg sajat
# = jelebol =3D lesz; betut es szamot nem kodol; vezerlokaraktert (TAB, CR, LF kivetelevel) nem ir.
# A valodi levelekben a be nem jelentett QP tobbnyire KEVERT: QP-kodolt torzs nyers HTML keretben, nyers URL-ekkel, 8 bites
# bajtokkal (a 304 ezer levelben talalt 203 ilyen reszbol 191). Ezert ket ut van:
#  - eros jel, ami veletlenul nem all elo: >=3 db =3D, vagy >=3 ervenyes tobb bajtos UTF-8 kodsor (=C3=A9), vagy >=3 szobelseji
#    ekezetes kod (cser=E9p), ha az = jelek legalabb 2%-a ilyen (nagy veletlen adatban par elofordul)  ->  QP, kiveve a beagyazott
#    nyers levelet (RAW_MAIL_RE). URL-parameter erteke elott egyik sem szamit: a nyers &midSig=3Dab.. erteke is kezdodhet igy,
#    es a level minden linkjeben ugyanaz az ertek ismetlodik.
#  - gyenge jel: >=2 lagy sortores, ami utan van folytatosor, vagy >=3 db =80..=FF kod, ami nem URL-parameter erteke (?id=95..)
#    ->  csak akkor QP, ha a resz szabalyos (7 bites, minden = jel ervenyes, egyik kod sem vezerlokarakter)
# A naptar kimarad: ott a QP a tulajdonsagok sajat kodolasa, es tele van NEV=NAGYBETU alakkal (PARTSTAT=ACCEPTED).
# A dontesek a QP_samples.mbox reszein ellenorizhetok ujra: tests/qp_detect.py
# a jelnek szamito kodok egy menetben: =3D, =80..=FF, es a lagy sortores, ami utan van folytatosor (es nem ==\n).
# A minta = jellel kezdodik, igy a kereses gyors; a legtobb reszben egy talalat sincs, es ott ennyi a teljes koltseg.
QP_SCAN_RE=re.compile(rb'=(?:3D|[89A-F][0-9A-F]|(?<!==)\r?\n(?=[^\r\n]))')
QP_3D_RE=re.compile(rb'=3D')
QP_HI_RE=re.compile(rb'=[89A-F][0-9A-F]')
QP_RUN_RE=re.compile(rb'=[89A-F][0-9A-F](?:=[89A-F][0-9A-F])+')          # egymast koveto 8 bites kodok
QP_HIW_RE=re.compile(rb'[A-Za-z]=[C-F][0-9A-F][a-z]')                     # ekezetes betu szo belsejeben
QP_URLPRE_RE=re.compile(rb'(?:[?&]|&amp;)[\w.%\[\]-]{1,64}\Z')            # URL-parameter neve kozvetlenul a jel elott: nyers URL, nem QP
QP_BAD_RE=re.compile(rb'=(?:(?![0-9A-F]{2}|\r?\n)|0[0-8BCEF]|1[0-9A-F]|7F)')  # ervenytelen = jel (kisbetus hexa is), vagy vezerlokarakter kodja
QP_SEL_RE=re.compile(rb'((?:[?&]|&amp;)[\w.%\[\]-]+)?=(?:([0-9A-F]{2})|(\r?\n))')

def qp_count(data,rex,off=0,stop=0):  # a talalatok szama azok nelkul, amik URL-parameter erteke elott allnak (stop: ennyinel megall)
    n=0
    for m in rex.finditer(data):
        p=m.start()+off  # az = jel helye
        if not QP_URLPRE_RE.search(data,max(0,p-69),p):
            n+=1
            if n==stop: break
    return n

def qp_detect(data,ctyp='text/plain'):
    if b'=' not in data or ctyp in ('text/calendar','application/ics'): return False
    toks=QP_SCAN_RE.findall(data)
    if len(toks)<2: return False
    n3=toks.count(b'=3D')
    nsoft=toks.count(b'=\n')+toks.count(b'=\r\n')
    nhi=len(toks)-n3-nsoft
    sure=n3>=3 and qp_count(data,QP_3D_RE,0,3)>=3
    if not sure and nhi>=6:
        n=0
        for m in QP_RUN_RE.finditer(data):
            try: bytes.fromhex(m[0].replace(b'=',b'').decode('ascii')).decode('utf-8'); n+=1
            except UnicodeDecodeError: pass
        sure=n>=3
    strong=sure
    if not strong and nhi>=3:
        n=qp_count(data,QP_HIW_RE,1)
        strong=n>=3 and n*50>=data.count(b'=')
    if strong and not RAW_MAIL_RE.search(data): return True
    if not sure and nsoft<2 and (nhi<3 or qp_count(data,QP_HI_RE,0,3)<3): return False
    return data.isascii() and not QP_BAD_RE.search(data)

# A kevert reszek nyers darabjaihoz nem nyul, csak azt a kodot oldja fel, ami QP-kodolotol szarmazhat (ezert nem a2b_qp):
#  - a vezerlokarakterre dekodolodo kod marad (width=100), es ami betu / szam lenne (height=30)
#  - URL-parameter ertekenek eleje marad (?id=95...), kiveve a =3D-t: kodolt szovegben a parameter = jele maga =3D
#  - a kisbetus hexa (width=device-width) es az ervenytelen = jel (="...") marad
#  - a sorvegi = lagy sortores, kiveve ==\n. Az attr=\n" NEM kivetel: idezojeles ertek vegen a valodi lagy sortores is ilyen
#    (class=3D"valami=\n"), 134 valodi reszben fordult elo.
# Igy a dekodolas vezerlokaraktert sosem hoz be.
def qp_decode(data):
    def f(m):
        pre,h=m[1],m[2]
        if h is not None:
            v=int(h,16)
            if v<32 and v not in (9,10,13) or v==127: return m[0]
            if 48<=v<=57 or 65<=v<=90 or 97<=v<=122: return m[0]
            if pre is not None and v!=0x3D: return m[0]
            return (pre or b'')+bytes((v,))
        s=m.start(3)-1  # a lagy sortores = jele
        if s>0 and data[s-1]==61: return m[0]
        return pre or b''
    return QP_SEL_RE.sub(f,data)

def undo_transfer(data,ctyp='text/plain'):
    for _ in range(3):  # tobbszorosen is lehet kodolva
        if B64_START_RE.match(data):
            lines=B64_BREAK_RE.sub(b'',data).split()
            s=b''.join(lines).rstrip(b'=')
            if len(s)%4==1 or NOT_B64_RE.search(s): break
            sure=len(lines)>1 and len(lines[0])>=40 and len(set(map(len,lines[:-1])))==1 and NOT_HEX_RE.search(s)
            d=a2b_base64(s+b'==')
            if NOT_TEXT_RE.search(d.rstrip(b'\0')): return d if sure or PDF_RE.match(d) else data
            d=d.rstrip(b'\0')
            if not sure:
                try: d.decode('utf-8')
                except UnicodeDecodeError:  # 8 bites kodlap: legalabb 3/4 resze ascii legyen
                    if len(re.findall(rb'[ -~\s]',d))*4<len(d)*3: break
        elif qp_detect(data,ctyp):
            d=qp_decode(data)
            if d==data: break  # nem volt mit feloldani
        else: break
        data=d
    return data


def header_end(data,p,pend):
    # a fejlec vege (abszolut pozicio): az elso ures sor utan, kulonben pend.
    # Egy menetben, a sorvegeken lepkedve: a ket kulon find() CRLF-es levelnel (ahol nincs \n\n) a resz vegeig
    # keresett, minden MIME-resznel ujra.
    i=data.find(b'\n',p,pend)
    if i==p: return i+1,b'\n'  # ures fejlec: az elso sor mar az elvalaszto
    if i==p+1 and data[p]==13: return i+1,b'\r\n'
    while i>=0:
        if i+1<pend and data[i+1]==10: return i+2,b'\n'
        if i>p and data[i-1]==13 and i+2<pend and data[i+1]==13 and data[i+2]==10: return i+3,b'\r\n'
        i=data.find(b'\n',i+1,pend)
    return pend,b'\n'

# decode='lazy' eseten a body dekodolasa (Content-Transfer-Encoding) csak keresre, a get_payload()-ban tortenik
def get_payload(eml):
    if "payload" not in eml and "_body" in eml:
        data,hsize,pend=eml["_body"]
        eml["payload"]=decode_body(data[hsize:pend], eml["encoding"])
    return eml.get("payload")

# a megadott tipus javitasa a tartalom eleje alapjan: csak a biztosan felismerheto PDF es RTF, minden mas tipus marad.
# decode='lazy' eseten sem dekodol, a base64-ben is a kezdetet keresi.
def fix_type(eml):
    if "payload" in eml: data,p=eml["payload"],0
    elif "_body" in eml: data,p=eml["_body"][:2]
    else: return
    b64="payload" not in eml and eml["encoding"]=="base64"
    if (PDF_B64_RE if b64 else PDF_RE).match(data,p): eml["ctyp"]="application/pdf"
    elif (RTF_B64_RE if b64 else RTF_RE).match(data,p): eml["ctyp"]="application/rtf"

# Hibas QP: a 255 feletti unicode kodot is %02X-szel irtak ki, igy 3 jegyu lett: =151 (U+0151) -> \x15 es "1"
QP_WIDE_RE=re.compile(rb'[\x10-\x17][0-9A-F]')

# mint a get_payload(), de a text/* reszeknel a jeloletlen base64 / QP kodolast is feloldja, es a tipust is javitja (fix_type).
# None: a szovegnek jelolt resz base64 kodolt binaris adat (a "payload" ekkor is a dekodolt adat, a tipusa nem valtozik)
def text_payload(eml):
    data=get_payload(eml)
    fix_type(eml)
    if data and eml["ctyp"].startswith("text/"):
        if eml["encoding"]=="quoted-printable": data=eml["payload"]=QP_WIDE_RE.sub(lambda m: chr(int("%x"%m[0][0]+chr(m[0][1]),16)).encode("utf-8"),data)
        d=undo_transfer(data,eml["ctyp"])
        if d is not data:
            # binaris, ha a feloldas (base64) hozott be vezerlokaraktert. Ami mar a nyers szovegben is ott volt, az nem szamit:
            # a QP-feloldas ilyet nem hoz be, es egy elszort vezerlokarakter miatt a resz nem veszhet el
            binary=NOT_TEXT_RE.search(d) and not NOT_TEXT_RE.search(data)
            data=eml["payload"]=d
            fix_type(eml)
            if binary and eml["ctyp"].startswith("text/"): return None
    return data

# a MIME-fa legnagyobb melysege: az ennel melyebben levo multipart / message reszeket nem bontjuk tovabb (sima
# levelkent kezeljuk, a tartalmuk nem szoveg, igy az eml2str kihagyja). Valodi levelben 3-4 szintnel melyebb nincs;
# korlat nelkul egy ~1000 szint melyen egymasba agyazott (rongalt / rosszindulatu) level RecursionError-t, sot a
# ct_param() except Exception-je miatt 'Cannot recover from stack overflow' fatalis hibat (abort) okozott.
MAX_MIME_DEPTH=10

PART_HDR_RE=re.compile(rb'[A-Za-z][-\w]*[ \t]*:(?!//)')  # fejlec-sor eleje (de nem http://...)
HDR_LINE_RE=re.compile(rb'^[A-Za-z][-.\w]*[ \t]*:(?!//)',re.M)  # van-e benne fejlecnek latszo sor
PART_HDRS_RE=re.compile(rb'(?:[A-Za-z][-.\w]*[ \t]*:(?!//)[^\n]*(?:\n|\Z)(?:[ \t]+[^\s][^\n]*(?:\n|\Z))*)+')  # osszefuggo fejlec-sorok, folytatosorokkal

# a torzs elso olyan "--xxx" sora, amit rogton Content-* fejlec kovet: ez a boundary, ha a megadott hianyzik vagy sehol nem fordul elo
GUESS_BO_RE=re.compile(rb'\n--([^\r\n]{1,200}?)[ \t]*\r?\nContent-',re.I)

CT_LINE_RE=re.compile(rb'^content-type[ \t]*:',re.I|re.M)  # Content-Type fejlec-sor barhol

NOT_B64_TEXT_RE=re.compile(rb'[^A-Za-z0-9+/=!\s]')  # base64-ben (a regi sendmail tordelesevel egyutt) nem fordul elo

CTE_OK=(b'',b'7bit',b'8bit',b'binary',b'base64',b'quoted-printable')

# a QP hibai: jelolt resznel az ervenytelen kod es a nyers 8 bites bajt, jeloletlen szovegnel maga a QP. Vezerlokarakter kodja csak
# szovegben hiba (=151 a U+0151 helyett is ilyen), binaris adatban nem.
QP_ERR_RE=re.compile(rb'=(?![0-9A-F]{2}|[ \t]*\r?\n|\s*\Z)')
QP_CTL_RE=re.compile(rb'=(?:0[0-8BCEF]|1[0-9A-F]|7F)')
def qp_errors(body,encoding,eml,errors):
    text=eml["ctyp"].startswith('text/')
    if encoding=='quoted-printable':
        if QP_ERR_RE.search(body) or (text and QP_CTL_RE.search(body)): mime_error(errors,2,"quoted-printable: invalid code")
        if not body.isascii(): mime_error(errors,1,"quoted-printable: 8 bit character")
    elif text and encoding!='base64' and eml["disp"]!='attachment' and eml["name"] is None and qp_detect(body,eml["ctyp"]):
        mime_error(errors,1,"quoted-printable text without declaration")

def parse_eml(data,debug=False,decode=False,level=0,p=0,pend=-1,errors=None):
    if errors is None: errors=[]  # (pontszam, indoklas) parok, az egesz levelre kozos
    if pend<0: pend=len(data)
    
    # find header size:
    hsize,newline=header_end(data,p,pend)
    if debug: print("parse_eml:", level, p,hsize, pend,  newline, data[p:p+32],data[hsize:hsize+32],data[pend-32:pend])
#    if level>0 and not data.startswith(b'Content-') and b'Content-' in data: print("BadHeader:",data[:120]) # MIME-Version: es Date: is szokott lenni legelol...

    # nincs ures sor a resz fejlece utan: a torzs ott kezdodik, ahol a fejlec-sorok elfogynak. Ha kesobb, mar a szovegben van
    # ures sor, akkor csak ha addig nem jon tobb fejlec: a behuzas nelkuli charset="..." sor utan meg jonni szokott a CTE
    if level>0:
        m=PART_HDRS_RE.match(data,p,hsize)
        if m and data[m.end():hsize].strip() and (hsize==pend or not HDR_LINE_RE.search(data,m.end(),hsize)): hsize=m.end(); mime_error(errors,1,"no empty line after the part header")

    # a fejlecet egy ures sor kettevagta: Content-Type csak a kovetkezo bekezdesben van
    if hsize<pend and data.find(b'\nContent-Type:',max(p-1,0),hsize)<0 and not CT_LINE_RE.search(data,p,hsize):
        q=header_end(data,hsize,pend)[0]
        b=data.find(b'\n--',hsize-1,q)
        if b>=0: q=b+1  # a boundary mar nem a fejlec resze
        if CT_LINE_RE.search(data,hsize,q): hsize=q; mime_error(errors,1,"header is split by an empty line")

    # process headers
    headers=[]
    hdr=None
    for rawline in data[p:hsize].split(b'\n'):
        line=rawline.rstrip(b'\r')
        if line and line[0] in [9,32]:
            if hdr is not None: hdr+=b' '+line.lstrip(b'\t ')  # arva folytatosor: nincs mihez fuzni
            continue
        if hdr: headers.append(hdr)
        hdr=line
    if hdr: headers.append(hdr)  # nincs ures sor a fejlec utan (hsize==pend): az utolso fejlec is kell

    # fejlec es ures sor nelkul, rogton szoveggel kezdodo MIME resz: egyik "fejlec" sem az, igy az egesz resz szoveg
    # (nem eleg az elso sort nezni: az lehet serult is, pl. ":essage-ID: ...", utana valodi fejlecekkel)
    if level>0 and data[p:hsize].strip() and not any(PART_HDR_RE.match(h) for h in headers): headers=[]; hsize=p; mime_error(errors,1,"MIME part without header")

    # parse Content-*: headers (get type/encoding/charset/filename)
    ct={}
    seen=set()
    for hdr in headers:
        h=hdr.split(b':',1)
        if len(h)<2: continue  # hibas, kettospont nelkuli fejlec
#        if debug: print(h)
        field=h[0].strip().lower()
        if len(hdr)>8192 and field not in (b'to',b'cc'): mime_error(errors,1,"header line too long")  # sok cimzett: rendes levelben is van
        if field in (b'content-type',b'content-disposition',b'content-transfer-encoding'):
            if field in seen: mime_error(errors,2 if field==b'content-transfer-encoding' else 1,"%s redefined"%field.decode())
            seen.add(field)
        if h[0].lower()==b'content-type': parse_ctyp(h[1],b'_ct',ct)
        if h[0].lower()==b'content-disposition': parse_ctyp(h[1],b'_cd',ct)
        if h[0].lower()==b'content-transfer-encoding':
            ce=ct.get(b'_ce')
            parse_ctyp(h[1],b'_ce',ct)
            if ct[b'_ce'].lower() not in CTE_OK: mime_error(errors,2,"unknown transfer-encoding: %r"%ct[b'_ce'][:40])
            if b'base64' in (ce,ct[b'_ce'].lower().replace(b'-',b'')): ct[b'_ce']=b'base64'  # tobb kozul a base64 nyer; a "base-64" is az
#    if debug: print(level,hsize,len(data),ct)

    ctyp=ct.get(b'_ct',b'').decode("us-ascii",errors="ignore").lower()
    guess=None
    if not ctyp or (ctyp.startswith('multipart/') and not ct.get(b'boundary')): guess=GUESS_BO_RE.search(data,max(hsize-1,0),pend)
    # nincs Content-Type, de a torzs boundary-kkel tagolt. Ha elotte is van Content-Type sor, az szovegkent idezett level (visszapattano)
    if guess and not ctyp:
        if CT_LINE_RE.search(data,hsize,guess.start()+1): guess=None
        else: ctyp='multipart/mixed'; mime_error(errors,3,"no content-type, but found a boundary")
    elif guess: mime_error(errors,3,"multipart without boundary parameter")
    cenc=ct.get(b'_ce',b'').decode("us-ascii",errors="ignore").lower()
    # base64-nek jelolt, de sima szoveg / html. Csak a nev nelkuli, nem csatolt szovegnel: a dekoder atugorja az idegen karaktereket,
    # igy egy (akar text/plain-nek jelolt) csatolmanyt az ele tett ponttal el lehetne rejteni
    if cenc=='base64' and ctyp.startswith('text/') and not any(k.startswith((b'name',b'filename')) for k in ct) and ct.get(b'_cd',b'').lower()!=b'attachment' and NOT_B64_TEXT_RE.search(data,hsize,min(hsize+200,pend)): cenc=''; mime_error(errors,2,"plain text marked as base64")
#    disp=ct.get(b'_cd',b'').decode("us-ascii",errors="ignore").lower()
    disp=ct[b'_cd'].decode("us-ascii",errors="ignore").lower() if b'_cd' in ct else None
#    cset=ct.get(b'charset',b'').decode("us-ascii",errors="ignore").lower()
    cset=ct[b'charset'].decode("us-ascii",errors="ignore").lower() if b'charset' in ct else None
    try:
        name=ct_param(ct,b'filename')
        if name is None: name=ct_param(ct,b'name')
    except Exception as e: # hdrdecode4 may fail for wrong codepage
        name="EXC!"
        if debug: print("FilenameExc:",repr(e))
    eml={"headers":headers, "raw":(p,pend), "size":pend-p, "hsize":hsize-p, "ct":ct, "ctyp":ctyp or 'text/plain', "charset":cset, "encoding":cenc, "disp":disp, "name":name, "parts":[]}

#    if b'name' in ct: print("FNAME:",hdrdecode4(ct[b'name']))
#    if b'filename' in ct: print("FNAME:",hdrdecode4(ct[b'filename']))

#  27140 MULTI: b'multipart/alternative'
#   1388 MULTI: b'multipart/mixed'
#   1701 MULTI: b'multipart/related'
#     23 MULTI: b'multipart/report'
#      1 MULTI: b'multipart/digest'
#      1 MULTI: b'multipart/parallel'
    if level==0: eml["_mime_errors"]=errors
    if level>=MAX_MIME_DEPTH and ctyp.startswith(('multipart/','message/')): mime_error(errors,3,"too deep MIME structure")
    if level<MAX_MIME_DEPTH and (guess or b'boundary' in ct) and ctyp.startswith('multipart/'):
        # split data by boundary to parts
        bo=b'--'+(guess[1] if guess else ct[b'boundary'])
        q=p=hsize # data=data[hsize:]
        first=True
        last=False
        while p<pend:
            p=data.find(bo,p,pend)
            _p=p
            if p<0 and first and not guess: # a megadott boundary sehol nincs: hatha mas van helyette
                guess=GUESS_BO_RE.search(data,hsize-1,pend)
                if guess:
                    mime_error(errors,3,"wrong boundary in the header")
                    if debug: print("BoundaryGuessed:",bo,guess[1])
                    bo=b'--'+guess[1]
                    p=q
                    continue
            if p<0 and first: mime_error(errors,3,"boundary not found")
            elif p<0 and not last: mime_error(errors,1,"no closing boundary")
            if p<0: # process data after the last boundary: (the end-boundary tag is missing too often...)
#                if first: print("BoundaryNotFound:",q,pend,bo) #, data[:100])
                if debug and not last: print("BoundaryNotFound:",q,pend,bo) #, data[:100])
                pp=p=pend
                if debug and data[q:q+8]!=b'Content-' and data[q:pend].strip(): print("PostBoundaryText:",q,p,len(data), data[q:pend])
                # kobor masodik zarosor: a szabalyos zaro boundary utan meg egy "--xxx--" sor all, csonkolt boundary-nevvel.
                # Nem szoveg, kimarad (kulonben rovid levelnel ez valtana le a valodi szoveget). Csak az egyetlen, szokoz nelkuli
                # "--" kezdetu sor ilyen; minden mas zaro boundary utani szoveg tovabbra is resz lesz.
                if last:
                    s=data[q:pend].split(None,1)
                    if len(s)==1 and s[0][:2]==b'--': q=pend
#                print(_p,p,pp)
            else:
                pp=p  # pp->start of next boundary
                p+=len(bo)
                if pp>0 and data[pp-1]==10:  # backward skip pre-boundary newline...  for compatibility with email lib :(
                    pp-=1
                    if pp>0 and data[pp-1]==13: pp-=1
                elif debug: print("BoundaryNoNewline:",q,pp,pend,bo)
            #if debug: 
            if data[p:p+2]==b'--':
                p+=2 # end boundary
                last=True
            if debug: print(level,"Boundary:",_p,first,last,q,pp,p,pend,data[pp:p],data[p:min(p+10,pend)])
            #  (p->end of next boundary)
            if p>=pend or data[p]<=32 or data[p:p+8]==b'Content-': # boundary string at EOF or followed by newline/whitespace or Content-*
                # found!
                part=data[q:pp]
                if part and len(part.strip())>2: # not empty block
                    if first and b'Content-Type:' in part: # headers before first boundary!
                        q+=part.find(b'Content-')  # workaround buggy emails
                        mime_error(errors,3,"header before the first boundary")
                        if debug: print("BoundaryFixCont:",q,data[q:q+20],part[:50])
                        first=False
                    if not first or len(part)>=300 or not (b'MIME' in part or b'multipart message' in part.lower() or b' mime format' in part.lower()): # skip empty/useless compatibility text!
                        if debug and first: print("PreBoundaryText:",len(part),part)
                        pe=parse_eml(data,debug,decode,level+1,p=q,pend=pp,errors=errors)
                        eml["parts"].append(pe)
#                    else: print("SkipUseless:",len(part),part)
                while p<pend and data[p]<=32 and data[p]!=10: p+=1 # skip whitespace
                if p<pend and data[p]==10: p+=1 # skip newline
                q=p
                first=False
            elif debug and data[p:p+4]!=b'_alt': print("BoundarySkip:",q,pp,p,data[pp:p],data[p:p+10])

    elif level<MAX_MIME_DEPTH and ctyp.startswith('message/') and cenc not in ('base64','quoted-printable'):
        # message/disposition-notification
        # message/rfc822
        pe=parse_eml(data,debug,decode,level+1,p=hsize,pend=pend,errors=errors)
        eml["parts"].append(pe)
    elif decode=='lazy':
        eml["_body"]=(data,hsize,pend)  # csak a get_payload() dekodolja (a csatolmanyokat igy nem kell)
    elif decode:
        # data, decode?
        body=data[hsize:pend]
        eml["payload"]=decode_body(body, cenc, errors=errors)
        qp_errors(body,cenc,eml,errors)
#        if not ctyp and len(eml["payload"].strip())<3: eml["payload"]=data[p:pend] # no headers, no body...

    return eml


# calls do_eml(headers,raw) for each email in mbox.  raw is either raw size (if getraw=False) or raw email (hdr+body) in bytes (if getraw=True)
# A fajl aktualis poziciojatol (f.tell()) olvas, es a vegpoziciot adja vissza (inkrementalis feldolgozashoz).
# mmap-pel dolgozik: a leveleket find()-dal vagja szet, soronkent csak a fejleceket nezi (a torzset nem jarja be).
# Az indulaskori fajlmeretig olvas; ami kozben hozzairodik, azt a kovetkezo hivas latja. A fajlt futas kozben nem
# szabad csonkolni (a lekepezett, de megszunt resz olvasasa SIGBUS-t okoz).
# A callback kifejezett False visszaterese a kovetkezo level elejen megallitja az olvasast.
MBOX_HDR_RE=re.compile(rb'[A-Za-z][-\w]*:(?!//)')  # fejlec-sor eleje (de nem http://...)

def readfolder(f,do_eml,keephdrs=['from','subject','x-deepspam','x-grey-ng'],getraw=False):
  start=f.tell()
  size=os.fstat(f.fileno()).st_size
  if start>=size: return start
  data=mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)  # a teljes fajl, de csak a tenylegesen olvasott lapok toltodnek be
  try:
    pos=start
    while pos<size:
      eml={"_fpos":pos}
      hdr=b''
      p=pos
      nl=data.find(b'\n',p)
      e=nl+1 if nl>=0 else size
      if data[pos:pos+5]==b'From ':
        eml["_from"]=data[pos:e].rstrip(b'\r\n').decode("us-ascii", errors="ignore")
      else:  # nem From sorral kezdodik (fajl eleje / kezdopozicio): az elso sor mar fejlec, akkor is, ha ures
        hdr=data[pos:e].rstrip(b'\r\n')
      p=e
      # fejlec-sorok az elso ures sorig
      blank=False
      hend=size
      while p<size:
        nl=data.find(b'\n',p)
        e=nl+1 if nl>=0 else size
        line=data[p:e].rstrip(b'\r\n') # The chars argument is a string specifying the set of characters to be removed.
        if len(line)==0: # empty line -> end of the header
          blank=True
          hend=e
        elif line[0] in (9,32): # starts with tab/space -> header continuation
          hdr+=line # keep whitespace?
          p=e
          continue
        if hdr:
          try:
            hdrname,hdrbody = hdr.split(b':',1)
            hdrname=hdrname.decode("us-ascii").lower()
            if hdrname in keephdrs: # csak ezek kellenek
              eml[hdrname]=hdrbody.lstrip().decode("utf-8", 'mixed')
          except Exception as ex:
            pass
#            print("INVALID:",hdr,"\n   EXC:", repr(ex))
        hdr=line
        p=e
        if blank: break
      if blank: eml["_hsize"]=hend-pos
      # a level vege: a kovetkezo "From " kezdetu sor a torzsben (ures sor nelkul a fajl vegeig fejlec)
      nxt=data.find(b'\nFrom ',hend-1) if blank else -1
      while nxt>=0: # csak akkor uj level, ha a From sor utan fejlec jon, kulonben a szoveg egy "From " kezdetu sora ("From Seville, ...")
        nl=data.find(b'\n',nxt+1)
        if nl<0 or nl+1>=size or MBOX_HDR_RE.match(data,nl+1): break  # a fajl vegen allo From sor: epp irodo uj level
        nxt=data.find(b'\nFrom ',nl)
      end=nxt+1 if nxt>=0 else size
      if not getraw and blank and data.find(b'\nContent-Disposition: attachment',hend-1,end)>=0: eml['_attach']=True
      proceed=do_eml(eml,data[pos:end] if getraw else end-pos)
      pos=end
      if proceed is False: break
  finally:
    data.close()
  f.seek(pos)
  return pos # EOF, vagy a kovetkezo level eleje, ha a callback megallitotta



hdr_re=re.compile(r'=\?([^?]*?)\?([qQbB])\?(.*?)\?=') # non-greedy matching   =? ... ? [bBqQ] ? ... ?=

def hdrdecode4(h):
    if type(h)!=str: h=h.decode("utf-8","mixed") # handle bytes input
    parts = hdr_re.split(h)
#    print(type(parts),parts)
    strips=[]
    while parts:
        textpart=parts.pop(0)
        if textpart and not textpart.isspace(): strips.append([textpart,None]) # ignore spaces between encoded parts!
        if parts:
            cset=parts.pop(0).lower().split('*')[0] # RFC 2231 nyelvjelolo levagasa:  =?UTF-8*hu?Q?...?=
            cfmt=parts.pop(0).lower() # csak q es b lehet!
            cenc=parts.pop(0)
#            print((cset,cfmt,cenc))
            try:
                # bytes-kent, mert az encoded-word-on beluli nyers 8 bites resz str-kent ValueError-t dobna
                if cfmt=='q': cdec=a2b_qp(cenc.replace("==","=").encode("utf-8"), header=True) # lehets=C3==A9ges
                else: cdec=a2b_base64(cenc.encode("utf-8")+b"===")
                # EVIL workaround: some utf8 strings are splitted in the middle of an utf8 character...
                if strips and strips[-1][1]==cset: #    try to concatenate these parts before decoding!
                    strips[-1][0]+=cdec
                else:
                    strips.append([cdec,cset])
            except Exception as e:
#                print(repr(e),cfmt,repr(cenc))
                strips.append([cenc,None])  # ne vesszen el, nyersen marad
    return fix_chars("".join(x[0] if x[1] is None else safe_decode(x[0],charset_name(x[1])) for x in strips))


# RFC 2231 parameter value continuations/encoding:  filename*=UTF-8''sz%C3%A1mla.pdf
#   filename*0*=UTF-8''hossz%C3%BA; filename*1*=_n%C3%A9v.pdf; filename*2=".pdf"
param_re=re.compile(rb'^\*(?:(\d+)(\*)?)?$')

def rfc2231_decode(ct,key):
    parts=[]
    for k,v in ct.items():
        if k.startswith(key+b'*'):
            m=param_re.match(k[len(key):])
            if m: parts.append((int(m.group(1) or 0), m.group(1) is None or m.group(2) is not None, v))
    if not parts: return None
    parts.sort()
    raw=b''
    cset='us-ascii'
    for i,(n,encoded,v) in enumerate(parts):
        if encoded:
            if i==0 and v.count(b"'")>=2:
                cs,lang,v=v.split(b"'",2)
                cset=cs.decode("us-ascii","ignore").lower() or 'us-ascii'
            v=unquote_to_bytes(v)
        raw+=v
    return fix_chars(safe_decode(raw,charset_name(cset)))

# decoded parameter value from parse_ctyp() dict: RFC 2231 (key*=...) preferred, then RFC 2047 (key=...)
def ct_param(ct,key):
    v=rfc2231_decode(ct,key)
    if v is None and key in ct: v=hdrdecode4(ct[key])
    return v


# az idezett nevben a [^\"\\] agbol a backslash ki van zarva: kulonben a \\. aggal egyutt n backslash exponencialisan
# sokfelekepp bomlik fel (idezojel + 40 backslash 11 masodpercre megallitotta a decode_from-ot)
from_re1=re.compile(r'^(?:(\"((?:\\.|[^\"\\])*?)\"\s*)|(.*?))\s*<([^>]*?)>$') # ("val\" ami"|vala mi) <emailcim>   -> \2|\3 <\4>
from_re2=re.compile(r'^(.*?)([^<>\")\s]*@[-.a-zA-Z0-9]*)\s*(\(.*\))?') # \1 emailcim (\3)   -> \3|\1 <\2>

# split From: header to Address and Name part (does not decode)
def parse_from(h):
    m=from_re1.match(h)
    if m:  # match!   new style:  name <address>
        return m.group(4),(m.group(2) or m.group(3) or "")
    m=from_re2.match(h)
    if m:  # match!   old style:  address (name)
        return m.group(2),(m.group(3) or m.group(1) or "")
#    print("BADdress:",h)
    return "",h  # no address found...

# split From: header to Address and Name part (and decode it)
def decode_from(h):
    a,n=parse_from(h.strip())
    n=hdrdecode4(n)
    if not a and '@' in n: a,n=parse_from(n.strip()) # workaround(=ugly hack) for base64-encoded email addresses...
#   print("%50s | %s"%(a,n))
    return a,n

    
