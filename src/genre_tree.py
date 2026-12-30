"""Genre taxonomy for Cadence Picks: tag cleanup, aliases, parent/child hierarchy.

Pure functions, stdlib only. A track's raw tags (e.g. "Indie-Rock", "synth pop; dream pop")
become canonical genres, and every canonical genre also counts toward its ancestors.
"""
import re
from typing import Dict, Iterable, List, Optional, Tuple

# One line per genre: "Parent > Name|alias|alias". Top-level genres use "> Name|alias".
_SPEC = """
> Rock|rock and roll|rock n roll|rock & roll
Rock > Indie Rock|indie|indie-rock|alternative|alt rock|alternative rock
Rock > Hard Rock
Rock > Classic Rock
Rock > Punk|punk rock
Rock > Post-Punk|post punk|darkwave
Rock > New Wave|new romantic|punk/new wave|synth rock
Rock > Dance-Rock
Rock > Proto-Punk
Rock > Glam Rock|glam
Rock > Rockabilly
Rock > Post-Grunge
Rock > Shoegaze|dream pop|noise pop
Rock > Garage Rock
Rock > Psychedelic Rock|psychedelic|psych rock|psych
Rock > Progressive Rock|prog rock|prog
Rock > Grunge
Rock > Math Rock
Rock > Emo
Rock > Southern Rock
Rock > Folk Rock
Indie Rock > Lo-Fi|lofi|lo fi|bedroom pop
Punk > Pop Punk
Punk > Hardcore
> Metal|heavy metal
Metal > Thrash Metal
Metal > Doom Metal|stoner metal|sludge
Metal > Black Metal
Metal > Death Metal
Metal > Metalcore
> Pop
Pop > Synthpop|synth pop|synth-pop|electropop
Pop > Indie Pop|jangle pop|twee
Pop > Dance Pop
Pop > Art Pop|chamber pop
Pop > K-Pop|kpop|korean pop
Pop > J-Pop|jpop|japanese pop
Pop > Teen Pop
Pop > Power Pop
Pop > Soft Rock|yacht rock|adult contemporary
> Electronic|electronica|edm|electro
Electronic > House|deep house|tech house|progressive house
Electronic > Techno|minimal techno
Electronic > Trance
Electronic > Drum and Bass|drum & bass|dnb|jungle
Electronic > Dubstep|brostep
Electronic > Ambient|drone|dark ambient
Electronic > IDM|glitch|intelligent dance music
Electronic > Downtempo|trip hop|trip-hop|chillout|chill out|chillwave
Electronic > Synthwave|retrowave|outrun
Electronic > Disco|nu-disco|nu disco|italo disco
Electronic > Breakbeat|big beat
Electronic > Electroclash
Electronic > UK Garage|2-step|grime
Electronic > New Age
> Hip-Hop|hip hop|hiphop|rap
Hip-Hop > Boom Bap|east coast hip hop
Hip-Hop > Trap
Hip-Hop > Conscious Hip-Hop|alternative hip hop|alt hip hop
Hip-Hop > Gangsta Rap|west coast hip hop|g-funk
Hip-Hop > Cloud Rap
> R&B|rnb|r and b|rhythm and blues|r&b/soul
R&B > Neo-Soul|neo soul
R&B > Contemporary R&B|urban|quiet storm
R&B > New Jack Swing
> Soul|northern soul|southern soul|motown
Soul > Funk|p-funk|funk soul
Soul > Gospel|gospel & religious
> Jazz
Jazz > Bebop|hard bop
Jazz > Cool Jazz|west coast jazz
Jazz > Jazz Fusion|fusion|jazz-rock
Jazz > Smooth Jazz
Jazz > Swing|big band
Jazz > Vocal Jazz|jazz vocal|jazz vocals
Jazz > Acid Jazz
Jazz > Nu Jazz
Jazz > Free Jazz|avant-garde jazz
> Blues
Blues > Delta Blues
Blues > Electric Blues|blues rock|chicago blues
> Folk|folk music
Folk > Indie Folk|freak folk|folktronica
Folk > Singer-Songwriter|singer songwriter
Folk > Americana|alt-country|alt country|roots rock|roots
Folk > Bluegrass|old-time
Folk > Celtic
> Country|country music
Country > Outlaw Country
Country > Country Pop
Country > Honky Tonk
> Classical|orchestral|baroque|romantic
Classical > Contemporary Classical|minimalism|modern classical|neoclassical
Classical > Opera
Classical > Soundtrack|score|film score|ost|stage & screen
> Reggae|roots reggae
Reggae > Dub
Reggae > Ska|two tone|2 tone
Reggae > Dancehall|reggaeton
> Latin|latin music|salsa|bossa nova|samba|cumbia|tropicalia|mpb
> World|world music|afrobeat|afrobeats|highlife|african
> Gospel & Christian|christian|ccm|worship
> Easy Listening|lounge|cocktail|space age pop|torch songs|exotica|bachelor pad
> Holiday|christmas|christmas music|seasonal
> Comedy|spoken word|spoken
> Children's|childrens|kids
> Experimental|avant-garde|noise|industrial|musique concrete
Experimental > Post-Rock|post rock
Experimental > Krautrock|kosmische
"""

# Common AllMusic-style tags -> canonical genre (alias key is normalized by _key).
_EXTRA = {
    "Electronic": ["Club", "Dance", "Club/Dance", "Alternative Dance", "Indie Electronic", "Electronica",
        "Dance-Punk", "Neo-Electro"],
    "Post-Punk": ["Post-Punk Revival", "New Wave/Post-Punk Revival", "Goth Rock", "Gothic Rock"],
    "Singer-Songwriter": ["Songwriter", "Alternative Singer", "Contemporary Singer",
        "Alternative Singer/Songwriter", "Contemporary Singer/Songwriter"],
    "Indie Rock": ["College Rock", "Britpop", "Alternative/Indie Rock", "Indie Pop/Rock"],
    "Classic Rock": ["Album Rock", "Arena Rock", "British Invasion", "British Trad Rock", "American Trad Rock"],
    "Progressive Rock": ["Art Rock"],
    "Punk": ["Punk Revival", "British Punk", "American Punk"],
    "Psychedelic Rock": ["Neo-Psychedelia", "British Psychedelia"],
    "Experimental": ["Experimental Rock", "Experimental Dub", "Avant-Garde", "Experimental Techno"],
    "Garage Rock": ["Garage Punk", "Garage Rock Revival"],
    "Soundtrack": ["Show/Musical", "Show Tunes", "Soundtracks"],
    "Disco": ["Post-Disco", "Neo-Disco"],
    "Country": ["Country-Rock", "Country Gospel", "Cowboy"],
    "Folk Rock": ["Country-Folk"],
    "Techno": ["Experimental Techno", "Ambient Techno", "Dub Techno"],
    "House": ["French House", "Left-Field House"],
    "Art Pop": ["Baroque Pop", "Left-Field Pop"],
    "Soul": ["Psychedelic Soul", "Retro-Soul", "Pop-Soul", "Smooth Soul", "Blue-Eyed Soul"],
    "Bebop": ["Bop", "Post-Bop"],
    "Dance Pop": ["Hi-NRG", "Euro-Dance"],
    "Boom Bap": ["Old-School Rap", "East Coast Rap"],
    "Conscious Hip-Hop": ["Political Rap"],
    "Reggae": ["Reggae-Pop", "Political Reggae"],
    "Jazz": ["Global Jazz", "Jazz Instrument"],
    "Cool Jazz": ["Cool"],
    "Blues": ["Regional Blues"],
    "Latin": ["Brazilian Traditions"],
    "Pop": ["AM Pop", "Vocal", "Vocal Pop", "Euro-Pop", "Girl Groups", "Ambient Pop", "Pop/Rock"],
    "Hip-Hop": ["Hardcore Rap", "Left-Field Rap", "Pop-Rap", "Golden Age"],
    "Gangsta Rap": ["West Coast Rap"],
    "Downtempo": ["Downbeat"],
    "Ambient": ["Ambient Dub", "Ambient House"],
    "Breakbeat": ["Ambient Breakbeat"],
    "World": ["International"],
    "Vocal Jazz": ["Standards"],
}

# Tags whose meaning depends on the rest of the track's tags ("Garage" is UK garage on an electronic
# record and garage rock on a rock one). normalize_tag returns [] for these; callers resolve them with
# resolve_ambiguous() once they know the track's dominant families.
AMBIGUOUS = {
    "garage": {"Electronic": "UK Garage", "Rock": "Garage Rock"},
    "hardcore": {"Electronic": "Techno", "Rock": "Hardcore", "Hip-Hop": "Gangsta Rap"},
    "dance": {"Electronic": "Electronic", "Pop": "Dance Pop"},
}

# Tags that carry no genre information.
_NOISE = frozenset({
    "", "other", "unknown", "misc", "miscellaneous", "none", "unclassifiable", "genre", "various",
    "music", "unspecified", "n/a", "na", "undefined", "seen live", "favorites", "favourite", "favorite",
    "my music", "owned", "albums i own", "all", "audio", "mp3", "flac", "lossless", "vinyl", "tracks",
})

_MODIFIERS = frozenset({"modern", "contemporary", "classic", "early", "traditional", "vintage", "new", "old",
                        "underground", "mainstream", "alternative", "adult", "american", "british", "uk", "us"})
_SPLIT_RE = re.compile(r"[;,|\\]+")  # "/" is NOT a separator here: AllMusic uses it inside one style name
_SQUASH_RE = re.compile(r"[^a-z0-9]+")


def _key(text: str) -> str:
    """Case, spacing, punctuation and 'and'/'&'/'n' variants collapse to one key."""
    t = str(text).lower().replace("&", " and ").replace("é", "e")
    t = re.sub(r"\b(n|'n')\b", " and ", t)
    return _SQUASH_RE.sub("", t)


def _build() -> Tuple[Dict[str, str], Dict[str, Optional[str]], Dict[str, str]]:
    canon: Dict[str, str] = {}      # key -> canonical name
    parent: Dict[str, Optional[str]] = {}
    alias: Dict[str, str] = {}      # key -> canonical name
    for line in _SPEC.strip().splitlines():
        par, _, rest = line.partition(">")
        par = par.strip() or None
        parts = [p.strip() for p in rest.split("|") if p.strip()]
        name, names = parts[0], parts[1:]
        canon[_key(name)] = name
        parent.setdefault(name, par)
        if par is not None and parent.get(name) is None:
            parent[name] = par
        for a in names:
            alias.setdefault(_key(a), name)
    for k, n in canon.items():
        alias.setdefault(k, n)
    for name, tags in _EXTRA.items():
        for t in tags:
            alias[_key(t)] = name
    return canon, parent, alias


_CANON, _PARENT, _ALIAS = _build()
SPEC_NAMES = frozenset(_PARENT)  # genres defined in the tree itself (excludes dynamic compounds)


def genres() -> List[str]:
    """All canonical genre names."""
    return list(_PARENT)


def parent_of(genre: str) -> Optional[str]:
    return _PARENT.get(genre)


def ancestors(genre: str) -> List[str]:
    """Parents from nearest to the top-level genre."""
    out: List[str] = []
    seen = {genre}
    cur = _PARENT.get(genre)
    while cur and cur not in seen:
        out.append(cur)
        seen.add(cur)
        cur = _PARENT.get(cur)
    return out


def top_level(genre: str) -> str:
    chain = ancestors(genre)
    return chain[-1] if chain else genre


def is_top_level(genre: str) -> bool:
    return _PARENT.get(genre, "x") is None


def _lookup(raw: str) -> Optional[str]:
    hit = _ALIAS.get(_key(raw))
    if hit:
        return hit
    words = str(raw).replace("-", " ").split()
    # Only harmless era/style modifiers may be dropped ("Modern Indie Rock"). Dropping others is how
    # "Ambient Dub" became Dub and landed under Reggae, so those stay their own genre or get an alias.
    i = 0
    while i < len(words) - 1 and words[i].lower() in _MODIFIERS:
        i += 1
        hit = _ALIAS.get(_key(" ".join(words[i:])))
        if hit:
            return hit
    return None


def _slash_tag(piece: str) -> List[str]:
    """Resolve "A/B". Slash tags are usually ONE compound style ("Punk/New Wave"), so splitting them blindly
    puts every New Wave artist in Punk. Rules:
      * pieces from different top-level families are a genuine combo ("Jazz/Blues", "Pop/Rock"): both count;
      * pieces from one family, or any unknown piece, make a single compound genre that only rolls up to
        that family, so it never claims a specific leaf genre it might not be."""
    subs = [x.strip() for x in piece.split("/") if x.strip()]
    hits = [_lookup(x) for x in subs]
    known = [h for h in hits if h]
    families = {top_level(h) for h in known}
    if known and len(known) == len(subs) and len(families) > 1:
        return list(dict.fromkeys(known))
    name = _title(piece)
    if len(families) == 1 and name not in _PARENT:
        _PARENT[name] = next(iter(families))  # dynamic, roll-up only
    return [name]


def normalize_tag(tag: str) -> List[str]:
    """Canonical genres for one raw tag. Unknown tags become their own genre."""
    raw = str(tag or "").strip()
    if not raw or _key(raw) in _NOISE:
        return []
    if _key(raw) in AMBIGUOUS:
        return []
    if _key(raw) in _ALIAS:
        return [_ALIAS[_key(raw)]]
    out: List[str] = []
    for piece in (p for p in _SPLIT_RE.split(raw) if p.strip()):
        p = piece.strip()
        if _key(p) in _NOISE:
            continue
        if _key(p) in _ALIAS:
            found = [_ALIAS[_key(p)]]
        elif "/" in p:
            found = _slash_tag(p)
        else:
            found = [_lookup(p) or _title(p)]
        for name in found:
            if name and name not in out:
                out.append(name)
    return out


def _title(text: str) -> str:
    t = re.sub(r"\s+", " ", text.strip())
    return t if (not t or any(c.isupper() for c in t)) else t.title()


def resolve_ambiguous(tag: str, family_votes: Dict[str, int]) -> List[str]:
    """Genre for an AMBIGUOUS tag, chosen by the track's strongest family among the options; [] if none fit."""
    options = AMBIGUOUS.get(_key(tag))
    if not options:
        return []
    ranked = sorted((family_votes.get(fam, 0), fam) for fam in options)
    votes, fam = ranked[-1]
    return [options[fam]] if votes > 0 else []


def normalize_tags(tags: Iterable[str]) -> List[str]:
    """Canonical genres for a list of raw tags, order-preserving and de-duplicated."""
    out: List[str] = []
    for tag in tags or []:
        for g in normalize_tag(tag):
            if g not in out:
                out.append(g)
    return out


def with_ancestors(canonical: Iterable[str]) -> List[str]:
    """Canonical genres plus every ancestor, order-preserving and de-duplicated."""
    out: List[str] = []
    for g in canonical:
        for x in [g] + ancestors(g):
            if x not in out:
                out.append(x)
    return out
