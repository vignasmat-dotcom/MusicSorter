"""Faux Ticketmaster et fausse recherche de villes, avec la forme exacte des réponses documentées."""
import json, http.server, urllib.parse, datetime as D, threading
T=D.date.today()
def ev(i,name,days,venue,city,lat,lon,who,genre="KnvZfZ7vAvF",gname="Dance/Electronic",hour="22:00:00",status="onsale",cc="BE",end=None):
    e={"name":name,"id":f"ev{i}","url":f"https://www.ticketmaster.be/event/{i}","images":[{"ratio":"16_9","url":"https://s1.ticketm.net/dam/a/%d_640.jpg"%i,"width":640,"height":360,"fallback":False},{"ratio":"3_2","url":"https://s1.ticketm.net/dam/a/%d_305.jpg"%i,"width":305,"height":203,"fallback":False}],"dates":{"start":{"localDate":(T+D.timedelta(days=days)).isoformat(),"localTime":hour,"dateTBD":False,"timeTBA":False,"noSpecificTime":False},"status":{"code":status}},"classifications":[{"primary":True,"segment":{"id":"KZFzniwnSyZfZ7v7nJ","name":"Music"},"genre":{"id":genre,"name":gname}}],"_embedded":{"venues":[{"name":venue,"city":{"name":city},"country":{"name":"Belgium","countryCode":cc},"location":{"longitude":str(lon),"latitude":str(lat)}}],"attractions":[{"name":n} for n in who]}}
    if end: e["dates"]["end"]={"localDate":(T+D.timedelta(days=end)).isoformat()}
    return e
E=[ev(1,"Tiësto",12,"Forest National","Bruxelles",50.8102,4.3266,["Tiësto","Mesto"]),ev(2,"Tiësto - VIP Package",12,"Forest National","Bruxelles",50.8102,4.3266,["Tiësto"]),ev(3,"Parking Forest National",12,"Forest National","Bruxelles",50.8102,4.3266,[]),
 ev(4,"Dimitri Vegas & Like Mike",47,"Sportpaleis","Anvers",51.2306,4.4413,["Dimitri Vegas & Like Mike","Lost Frequencies"]),ev(5,"Stromae",60,"Palais 12","Bruxelles",50.9007,4.3388,["Stromae"],"KnvZfZ7vAev","Pop","20:00:00"),
 ev(6,"Armin van Buuren",80,"Ziggo Dome","Amsterdam",52.3137,4.9372,["Armin van Buuren"],cc="NL"),ev(7,"Techno Kelder",9,"Kompass","Gand",51.0379,3.7376,["Amelie Lens","Farrago"]),ev(8,"Festival annulé",20,"Plaine","Namur",50.46,4.86,["Tiësto"],status="cancelled"),ev(9,"Avicii Tribute Night",30,"Reflektor","Liège",50.6457,5.5736,["Avicii Tribute"]),
 ev(10,"Orchestre royal",33,"Bozar","Bruxelles",50.8449,4.3596,["Orchestre royal"],"KnvZfZ7vAeJ","Classical","19:30:00"),ev(11,"Bassjackers",101,"Spiroudome","Charleroi",50.4096,4.4561,["Bassjackers"],status="rescheduled")]
class H(http.server.BaseHTTPRequestHandler):
    seen=[]
    def log_message(self,*a): pass
    def do_GET(self):
        u=urllib.parse.urlparse(self.path); q={k:v[0] for k,v in urllib.parse.parse_qs(u.query).items()}; code=200
        if u.path=="/v1/search": b={"results":[{"id":1,"name":"Namur","latitude":50.4669,"longitude":4.86746,"country_code":"BE","country":"Belgique","admin1":"Wallonie","admin2":"Province de Namur"},{"id":2,"name":"Namur","latitude":45.9,"longitude":-74.9,"country_code":"CA","country":"Canada","admin1":"Québec"}]} if q.get("name","").lower().startswith("nam") else {}
        else:
            H.seen.append(q)
            if q.get("apikey")!="bonne-cle": code,b=401,{"fault":{"faultstring":"Invalid ApiKey"}}
            else:
                L=E if "keyword" not in q else [e for e in E if q["keyword"].lower()[:5] in json.dumps(e,ensure_ascii=False).lower()]
                if "keyword" not in q: L=[e for e in L if e["_embedded"]["venues"][0]["country"]["countryCode"]=="BE"]
                b={"page":{"size":200,"totalElements":len(L),"totalPages":1,"number":0}}
                if L: b["_embedded"]={"events":L}
        raw=json.dumps(b).encode(); self.send_response(code); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
def go(port=0):
    s=http.server.ThreadingHTTPServer(("127.0.0.1",port),H); threading.Thread(target=s.serve_forever,daemon=True).start(); return s
if __name__=="__main__": s=http.server.ThreadingHTTPServer(("127.0.0.1",8199),H); s.serve_forever()
