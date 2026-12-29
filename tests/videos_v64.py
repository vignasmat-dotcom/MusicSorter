"""Vraies réponses de YouTube (28/12/2026), réduites au nécessaire : recherche -> [(titre, chaîne, durée, description)]."""
VIDEOS = {
 "50 Cent Disco Inferno Modnyy": [("50 Cent - Disco Inferno (Modnyy Remix) [DropUnited Exclusive]", "DropUnited", "3:57", "FREE DOWNLOAD/EXTENDED: Turn on notifications"),
   ("50 Cent - Disco Inferno (Modnyy Afro House Remix)", "AFRODITE", "3:25", "Find our music on Spotify here"), ("50 CENT - DISCO INFERNO (ndpower music remix)", "Nurettin Dovan", "3:36", "")],
 "Netherworld Atlantis": [("Atlantis", "Netherworld - Topic", "6:28", "Provided to YouTube by Bamboo Artists Atlantis · Netherworld Atlantis ℗ 2023 Bamboo Artists Released on: 2023-"),
   ("Atlantis (Edit)", "Netherworld - Topic", "2:27", "Provided to YouTube by Bamboo Artists Atlantis (Edit) · Netherworld Atlantis ℗ 2025"), ("Netherworld - Atlantis (Cosmyra Hardstyle Bootleg)", "Cosmyra", "2:31", "Follow on Spotify")],
 "Banging Record Point Blanc Remix": [("Junior Waxx - Bangin record (Point Blanc rmx)", "Point Blanc", "3:11", ""), ("Banging Record (Point Blanc Remix) 170 bpm", "Makina", "4:16", "temazo a 170 bpm (Masia)"),
   ("Banging Record (Point Blanc Remix)", "Junior Waxx - Topic", "4:48", "Provided to YouTube by Toffmusic BVBA Banging Record (Point Blanc Remix) · Junior Waxx Lollycock ℗ Toffmusic")],
 "CID Jumpin' vs. Calabria WeDamnz": [("CID, Westend vs. Alex Gaudino - Jumpin' vs. Calabria (WeDamnz Mashup)", "WeDamnz", "4:35", ""), ("CID, Westend vs. Alex Gaudino - Jumpin' vs. Calabria (WeDamnz Mashup)", "untz untz", "4:35", "")],
 "Pat B Conjo": [("Pat B - Conjo", "DJ Pat B", "2:14", "Introducing the electrifying sounds of DJ Pat B's USB 3.0 Album, packed with 18 mind-blowing jumpstyle tracks."), ("pat b livestream 23.04.26", "DJ Pat B", "1:03:11", "live & direct from the pat b studio."), ("Pat B - Heroine Again", "DJ Pat B", "1:43", "")],
 "Pat B In Your Head": [("Pat B & Danger Hardcore Team - In Your Head", "DJ Pat B", "3:20", "18 mind-blowing jumpstyle tracks."), ("[FREE] Pat B & Danger Hardcore Team - In Your Head [YELLOWFEVERX03] By deejaypatb", "nando Ferrer", "3:56", "")],
 "Kiss My Eyes": [("Kiss My Eyes (Amarcord Remix)", "Bob Sinclar", "7:30", "Provided to YouTube by Wagram Kiss My Eyes (Amarcord Remix) · Bob Sinclar Kiss My Eyes ℗ Yellow Productions"), ("Karther, Matheu Caz - Kiss my eyes (Edit)", "Karther", "6:23", ""), ("Bob Sinclar - Kiss My Eyes (That Kid Chris Remix)", "TKC Music", "10:25", "")],
 "LE TERRORISTE HARDCORE": [("LE TERRORISTE | HARDCORE |", "DOPAMINE DEMON (archive)", "3:27", "frenchcore bootleg."), ("Au coeur de l'extreme droite ultra nationaliste", "Investigation et Documentaire Société", "55:01", "")],
 "Magic Melody Jumpstyle": [("Dj Anonymous - Magic Melodie", "Tim K", "4:29", "jump 4 life."), ("Magic Melody", "BinumOfficial", "3:30", "Provided to YouTube by Babaorum Records Magic Melody · Binum La Bush Temple of House"), ("jumpstyle song (magic melody)", "B20teg", "4:04", "anonymous- magic melody (jumpstyle song)")],
 "Rando Raid Hard Techno": [("Rando Raid (Original Mix)", "H! DUDE OFFICIAL", "5:27", "Provided to YouTube by Label Engine Rando Raid (Original Mix) · H! Dude Rando Raid ℗ DSR Digital"), ("Ran-D - Zombie (official videoclip)", "Ran-D", "4:01", "")],
 "Swerve It Drum & Bass": [("Swerve It", "BOU", "2:48", "Provided to YouTube by Cygnus Music Ltd Swerve It · Bou · Camo & Krooked · Mefjus · Mila Falls · P Money · D D"), ("Bou x Camo & Krooked x Mefjus - Swerve It (feat. Mila Falls, P Money, D Double E)", "DnB Radio", "2:48", ""),
   ("Bou, Camo & Krooked, Mefjus, Mila Falls, P Money and D Double E - Swerve It | JUMP UP DNB", "JUC Drum & Bass", "2:47", "| JUMP UP DNB ...")],
 "Upsilone Believe": [("Upsilone - Believe (Karaoke Version)", "Upsilone", "2:42", ""), ("Upsilone x Cher - Believe (Thiérry Cruchot Remix)", "Thiérry Cruchot Music", "4:38", ""), ("Upsilone - Feel Free (ft. Eloise Keeble) [Official Video]", "Upsilone", "2:21", "")],
 "VICTOIRE RELOADED AOCIZ rmx": [("VALD - VICTOIRE RELOADED AOCIZ rmx", "VALD", "3:12", "PANDEMONIUM RELOADED - Vald x Vladimir Cauchemar x Todiefor"), ("VALD - VICTOIRE RELOADED AOCIZ rmx (AMV)", "Daftworld", "3:13", ""), ("VALD - SUPERMAN RELOADED AOCIZ rmx", "VALD", "2:33", "")],
 "Vengaboys Boom, Boom, Boom, Boom!! Prezioso, Alyon Mylian": [("Vengaboys - Boom Boom Boom Boom!! (Prezioso x Alyon & Mylian Hardstyle Bootleg)", "Yenno", "3:00", "(That's not my song) I'm re-uploading this"), ("Vengaboys - Boom, Boom, Boom, Boom!! (Prezioso, Alyon & Mylian Hardstyle Remix)", "DJ TGS", "3:28", ""), ("Vengaboys - Boom boom boom boom (Prezioso remix)", "Vojta Jeřábek", "3:24", "")],
 "Who was it Khnun VIP Remix": [("Who was it? (Khnun VIP Remix)", "DJ Ruffneck - Topic", "4:21", "(Khnun VIP Remix) · DJ Ruffneck · KnightVision · Khnun VIP Hardcore Never Dies ℗ Rige Entertainment"), ("KnightVision, DJ Ruffneck - Who Was It (DJ Ruffneck Khnum VIP Remix)", "Gabber Hakken Spain", "3:04", ""), ("RUFFNECK as KNIGHTVISION - WHO WAS IT? (Khnum VIP)", "BORDER OF CHAOS aka Mik", "4:18", "")],
 "Zatox Alles Verbrennt DJ TMTZ Hardstyle Remix": [("Zatox - Alles Verbrennt [DJ TMTZ Hardstyle Remix] #hardstyle #remix", "DJ-TMTZ", "2:47", "Alles Verbrennt gets the full festival treatment!")],
 "Heroine Jumpstyle": [("Papi Jumper - Heroine (Se droguer c'est mal)", "Papi Jumper", "2:15", "Papi Jumper - Heroine"), ("Heroine (Pat B Remix)", "Dutch Disorder - Topic", "2:24", "Provided to YouTube by The Orchard Enterprises Heroine (Pat B Remix) · Dutch Disorder · Pat B · Patrick Burremans")],
}
ABOUT = {
 "Heroine (Pat B Remix)": {"shortDescription": "Provided to YouTube by The Orchard Enterprises\n\nHeroine (Pat B Remix) · Dutch Disorder · Pat B · Patrick Burremans\n\nHeroine\n\n℗ 2021 YELLOW FEVER\n\nReleased on: 2021-10-29\n\nAuto-generated by YouTube.", "keywords": ["Dutch Disorder", "Pat B", "Patrick Burremans", "Heroine"]},
 "Pat B - Conjo": {"shortDescription": "Introducing the electrifying sounds of DJ Pat B's USB 3.0 Album, packed with 18 mind-blowing jumpstyle tracks.", "keywords": ["pat b", "jumpstyle", "dj pat b jumpstyle", "conjo"]},
}


def renderer(row, i=0):
    t, by, dur, text = row
    vid = f"v{abs(hash((t, by))) % 10 ** 10:010d}"
    return {"videoRenderer": {"videoId": vid, "title": {"runs": [{"text": t}]}, "ownerText": {"runs": [{"text": by}]}, "lengthText": {"simpleText": dur},
                              "detailedMetadataSnippets": [{"snippetText": {"runs": [{"text": text[:9]}, {"text": text[9:], "bold": True}]}}] if text else []}}


def page(rows):
    return {"contents": {"twoColumnSearchResultsRenderer": {"primaryContents": {"sectionListRenderer": {"contents": [{"itemSectionRenderer": {"contents": [renderer(r) for r in rows]}}]}}}}}


def find(q):
    """La recherche enregistrée la plus proche des mots demandés."""
    import re
    W = lambda s: set(re.findall(r"[a-z0-9]+", s.lower()))                 # noqa: E731
    best = max(VIDEOS, key=lambda k: len(W(k) & W(q)) / max(1, len(W(k) | W(q))))
    return VIDEOS[best] if len(W(best) & W(q)) / max(1, len(W(best) | W(q))) >= 0.45 else []


def about(vid):
    for rows in VIDEOS.values():
        for r in rows:
            if renderer(r)["videoRenderer"]["videoId"] == vid:
                return {"videoDetails": ABOUT.get(r[0], {"shortDescription": r[3], "keywords": []})}
    return {}
