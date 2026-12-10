"""Vaste rapportteksten en de bibliotheek met bevindingen.

Placeholders tussen accolades worden ingevuld door het programma:
{datum}, {schaal_buiten}, {schaal_binnen}.
"""

ORGANISATION = "Energy Common Leidschendam-Voorburg (EC-LV)"
ORGANISATION_SHORT = "EC-LV"
REPORT_TITLE = "Warmtescan"

# Stijl: we spreken de bewoner aan met "u" en "uw woning"; de energiecoaches zijn "we".
INTRO = [
    "Op {datum} hebben we, energiecoaches van " + ORGANISATION + ", warmtebeelden gemaakt van uw woning. "
    "Een warmtecamera laat zien hoe warm de oppervlakken van uw woning zijn. Op een koude ochtend, terwijl "
    "het binnen warm is, laten warmere plekken aan de buitenkant zien waar warmte naar buiten lekt: "
    "bijvoorbeeld door een kier, ontbrekende isolatie of een koudebrug.",
    "Om de beelden betrouwbaar en onderling vergelijkbaar te maken, werken we volgens een vast protocol. U heeft "
    "vooraf alle ruimtes van uw woning op 20 °C gestookt. We meten vroeg in de ochtend bij een lage "
    "buitentemperatuur, bij voorkeur voor zonsopkomst en bij droog weer met weinig wind. We hebben alle beelden "
    "in dit rapport met dezelfde instellingen doorgerekend en ze gebruiken dezelfde kleurschaal. Dezelfde kleur "
    "betekent dus overal dezelfde temperatuur.",
]

HOW_TO_READ_TITLE = "Zo leest u de warmtebeelden"
HOW_TO_READ = [
    ("Kleur is temperatuur van het oppervlak",
     "Elke kleur hoort bij een temperatuur; de schaal staat naast elk beeld. Voor de buitenbeelden gebruiken "
     "we de schaal {schaal_buiten}, voor de binnenbeelden de schaal {schaal_binnen}."),
    ("Vergelijk gelijke delen met elkaar",
     "Is een plek warmer dan hetzelfde materiaal ernaast, dan kan daar warmte verloren gaan. Ramen en deuren "
     "zijn van nature warmer dan een goed geïsoleerde muur; dat is op zich geen gebrek."),
    ("Nummers in het beeld",
     "De genummerde punten staan ook op de gewone foto, zodat u ziet om welke plek het gaat. Is een punt een "
     "referentie (ref.), meestal een gewoon stuk muur, dan ziet u bij de andere punten hoeveel warmer of kouder "
     "het daar is. De temperatuur zelf kan enkele graden afwijken; verschillen binnen één beeld zijn betrouwbaar."),
    ("Kompasroos",
     "De kompasroos bij een beeld laat zien naar welke windrichting de gevel kijkt. De pijl geeft aan waar de "
     "wind tijdens de scan vandaan kwam."),
]

PITFALLS_TITLE = "Waar u op moet letten"
PITFALLS = [
    ("Spiegeling",
     "Glas, metaal, geglazuurde tegels en glanzende kozijnen weerspiegelen warmtestraling uit de omgeving, "
     "zoals van de lucht, bomen of het huis aan de overkant. Glas is voor de warmtecamera bovendien "
     "ondoorzichtig: u kijkt dus niet naar binnen. Bij ramen zijn we daarom voorzichtig met conclusies. Een "
     "warme rand langs dubbel glas is de afstandhouder tussen de ruiten; die ziet u bij vrijwel alle dubbele "
     "beglazing."),
    ("Zon",
     "Stenen gevels houden zonnewarmte uren vast. Daarom meten we vroeg in de ochtend. Stond een gevel de "
     "vorige middag in de zon, dan kan die nog iets warmer zijn dan de andere gevels."),
    ("Hoeken en beschutting",
     "Binnenhoeken, plekken onder een overstek en muren achter struiken koelen minder af en lijken daardoor "
     "warmer. Buitenhoeken koelen juist sneller af. Dat zegt op zich niets over de isolatie van uw woning."),
    ("Kleur van de gevel",
     "Of een gevel zwart of wit is, maakt voor de warmtecamera vrijwel niet uit. Ziet u een verschil tussen een "
     "donker en een licht paneel, dan komt dat meestal door de constructie erachter. Kaal metaal is een "
     "uitzondering: dat meet de camera altijd te laag."),
    ("Zware bouwdelen",
     "Betonnen balkons, vloerranden en dikke muren koelen 's nachts langzaam af. Zij kunnen warmer lijken, "
     "zonder dat er warmte uit uw woning weglekt."),
    ("Vocht en wind",
     "Een natte gevel koelt af door verdamping en lijkt daardoor kouder. Wind koelt warme plekken af en kan "
     "verschillen verbergen."),
]

LIMITS_TITLE = "Wat deze scan wel en niet zegt"
LIMITS = [
    "Deze warmtescan is een indicatie door vrijwillige energiecoaches. Het is geen gecertificeerd "
    "thermografisch onderzoek, zoals beschreven in NEN-EN-ISO 6781-1.",
    "We zien alleen de temperatuur van oppervlakken. De oorzaak leiden we af uit wat we zien en wat we van uw "
    "woning weten. U kent uw woning het best: herkent u iets niet, laat het ons dan weten.",
    "We berekenen geen warmteverlies in watt of in euro's.",
    "Wilt u zekerheid voordat u maatregelen neemt? Laat dan nader onderzoek doen, zoals een blowerdoortest, "
    "een inspectie van de spouw met een boroscoop of advies van een erkend isolatiebedrijf. We denken graag "
    "met u mee.",
]

# Beoordeling per beeld: sleutel -> (label, uitleg, kleur RGB)
ASSESSMENTS = {
    "geen": ("Geen bijzonderheden", "Geen aanwijzing voor extra warmteverlies.", (46, 125, 50)),
    "aandacht": ("Aandachtspunt", "Mogelijk warmteverlies; de moeite waard om na te gaan.", (198, 135, 0)),
    "verbeterkans": ("Duidelijke verbeterkans", "Duidelijke aanwijzing voor warmteverlies.", (196, 69, 20)),
    "onbekend": ("Niet te beoordelen", "Dit beeld laat geen conclusie toe.", (110, 117, 125)),
}
ASSESSMENT_ORDER = ["verbeterkans", "aandacht", "geen", "onbekend"]

# Bibliotheek met bevindingen: sleutel -> (naam, standaardtoelichting, standaardadvies, standaardbeoordeling)
FINDINGS = {
    "geen": (
        "Geen bijzonderheden",
        "De temperatuur is hier gelijkmatig. We zien geen aanwijzing voor warmteverlies.",
        "",
        "geen",
    ),
    "kier": (
        "Kier of luchtlek",
        "Hier is een warme rand of veeg te zien. Dat wijst vaak op warme lucht die door een kier naar buiten "
        "stroomt, bijvoorbeeld langs een kozijn, een deur of een aansluiting.",
        "U kunt kieren dichten met tochtstrips, kit of schuim. Dat is meestal goedkoop en u merkt het direct.",
        "aandacht",
    ),
    "koudebrug": (
        "Koudebrug",
        "Hier is een warme lijn te zien, bijvoorbeeld bij een latei, vloerrand of balkon. Dat is een koudebrug: "
        "een bouwdeel dat de isolatie onderbreekt en warmte naar buiten geleidt.",
        "Een koudebrug is achteraf vaak lastig op te lossen. Laat er bij een verbouwing of na-isolatie aandacht "
        "aan besteden.",
        "aandacht",
    ),
    "isolatie": (
        "Isolatie ontbreekt of is onvolledig",
        "Hier is een vlak of vlekkenpatroon warmer dan de rest van de gevel. Dat kan wijzen op ontbrekende, "
        "verzakte of onvolledige isolatie in de spouw, het dak of een paneel.",
        "Laat de isolatie controleren, bijvoorbeeld met een boroscoop. Na-isoleren is vaak goed mogelijk en "
        "verdient zich meestal terug.",
        "verbeterkans",
    ),
    "raam_deur": (
        "Raam, deur of paneel",
        "Ramen, deuren en panelen zijn warmer dan de muur eromheen. Dat is normaal, maar hoeveel warmer hangt af "
        "van het soort glas en deur.",
        "Heeft u enkel glas of ouder dubbel glas, dan kunt u HR++ of triple glas overwegen. Bij deuren helpen "
        "tochtstrips en een tochtborstel in de brievenbus.",
        "aandacht",
    ),
    "ventilatie": (
        "Ventilatie",
        "Bij een ventilatierooster, afzuiging of open raam stroomt warme lucht naar buiten. Ventileren is nodig "
        "voor gezonde lucht in uw woning.",
        "Zet roosters niet dicht. Controleer wel of roosters en kleppen goed sluiten waar dat de bedoeling is.",
        "geen",
    ),
    "schijnbaar": (
        "Schijnbaar warm (spiegeling, beschutting of zware bouwdelen)",
        "De warmere plek komt hier waarschijnlijk niet door warmteverlies, maar door spiegeling, een beschutte "
        "plek of warmte die in een zwaar bouwdeel is opgeslagen.",
        "",
        "geen",
    ),
    "overig": ("Overig", "", "", "aandacht"),
}
FINDING_ORDER = ["geen", "kier", "koudebrug", "isolatie", "raam_deur", "ventilatie", "schijnbaar", "overig"]

CHECK_LEVEL_LABELS = {"ok": "In orde", "info": "Ter info", "warn": "Let op", "error": "Afwijking"}
