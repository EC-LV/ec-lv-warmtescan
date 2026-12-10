"""Het EC-LV-scanprotocol zoals ingebakken in deze versie van het programma.

Wijzigingen hierin alleen na een groepsbesluit; verhoog dan PROTOCOL_VERSION.
Het versienummer komt in de voettekst van elk rapport.
"""

PROTOCOL_VERSION = "2026.1-concept"

# Locatie voor de zonsopkomst-controle (Leidschendam-Voorburg)
LOCATION_NAME = "Leidschendam-Voorburg"
LATITUDE = 52.083
LONGITUDE = 4.392
TIMEZONE = "Europe/Amsterdam"

# Cameraklok. De E8xt slaat tijdzone UTC+0 op terwijl de klok met de hand op de wandklok wordt gezet.
# 'wintertijd': klok staat het hele jaar op Nederlandse wintertijd (UTC+1)  <- advies, hoeft nooit om
# 'nl': klok wordt bij zomer-/wintertijd omgezet; 'utc': klok staat op UTC
CAMERA_CLOCK_DEFAULT = "wintertijd"
CAMERA_CLOCK_OPTIONS = {"wintertijd": "Wintertijd, het hele jaar (UTC+1)",
                        "nl": "Nederlandse tijd (zomer- en wintertijd)",
                        "utc": "UTC"}

# Camera-instellingen die het protocol voorschrijft
EMISSIVITY = 0.95
EMISSIVITY_TOLERANCE = 0.005
REFLECTED_TEMP_TOLERANCE_K = 2.0      # t.o.v. de gemeten buiten- of binnentemperatuur

# Alle temperaturen in het rapport worden opnieuw berekend uit de ruwe meetwaarden met
# emissiviteit = EMISSIVITY en gereflecteerde temperatuur = gemeten buiten-/binnentemperatuur.
# Zo maakt het niet uit wat er op de camera stond: elk rapport rekent hetzelfde.
RECALCULATE_WITH_PROTOCOL = True

# Vaste kleurschalen (°C). Per huis aan te passen; afwijking komt in het rapport.
SCALE_OUTDOOR = (0.0, 10.0)
SCALE_INDOOR = (10.0, 20.0)
DEFAULT_PALETTE = "regenboog"

# Binnen/buiten automatisch herkennen: mediaan oppervlaktetemperatuur boven deze waarde = binnen
INDOOR_MEDIAN_THRESHOLD = 12.0

# Groeperen per huis: een gat van meer dan zoveel minuten tussen twee opnames = volgend huis
SESSION_GAP_MINUTES = 45

# Waarschuwingsdrempels
MIN_DELTA_T_K = 10.0                  # verschil binnen - buiten
OUT_OF_SCALE_WARN_FRACTION = 0.25     # deel van het beeld buiten de kleurschaal
SUNRISE_MARGIN_MIN = 0                # na zonsopkomst + marge = waarschuwing

# Scanseizoen (maanden). Buiten het seizoen: waarschuwing en controle op zon van de vorige dag.
SEASON_MONTHS = (12, 1, 2)

# Weeroordeel. Bronnen: BRE Report 176 / NEN-EN 13187 zoals samengevat door de branche
# (wind < 10 m/s, geen neerslag vlak voor of tijdens, binnen-buiten >= 10 K gedurende 24 uur,
# buitentemperatuur binnen +/-10 K over 24 uur en +/-3 K tijdens de meting en het uur ervoor,
# minstens 4 uur geen directe zon). De overige grenzen zijn EC-LV-voorstellen (concept).
WEATHER_WIND_MAX_MS = 10.0              # norm (bovengrens): daarboven 'nauwelijks te zien'
WEATHER_WIND_FACADE_NOTE_MS = 4.0       # voorstel: vanaf hier 'redelijk' + waarschuwing aan de coach
WEATHER_WIND_FACADE_STRONG_MS = 7.0     # voorstel: vanaf hier 'ongunstig'
WEATHER_PRECIP_HOURS_BEFORE = 6         # voorstel: neerslag in de uren ervoor -> mogelijk natte gevel
WEATHER_PRECIP_MIN_MM = 0.1
WEATHER_TEMP_STABLE_24H_K = 10.0        # norm
WEATHER_TEMP_STABLE_SCAN_K = 3.0        # norm
WEATHER_CLEAR_SKY_PCT = 30              # voorstel: bewolking onder deze waarde = heldere lucht
WEATHER_SUN_PREVIOUS_DAY_H = 1.0        # voorstel: buiten seizoen, zon vorige middag op Z-gevels
SUN_FACING = ("ZO", "Z", "ZW", "W")

# Daglichtcontrole (indicatief: de fotocamera stelt de belichting automatisch bij)
DAYLIGHT_BRIGHT_LEVEL = 120             # gemiddelde helderheid 0..255
DAYLIGHT_EARLY_MIN = 20                 # minuten voor zonsopkomst

# Externe bronnen
OPEN_METEO_URL = "https://archive-api.open-meteo.com/v1/archive"
PDOK_LOCATIE_URL = "https://api.pdok.nl/bzk/locatieserver/search/v3_1/free"
PDOK_BAG_WFS_URL = "https://service.pdok.nl/lv/bag/wfs/v2_0"
PDOK_LUCHTFOTO_WMS_URL = "https://service.pdok.nl/hwh/luchtfotorgb/wms/v1_0"
PDOK_LUCHTFOTO_LAYER = "Actueel_orthoHR"
HUISCHECK_URL = "https://duurzame.tools/api/v1/huischeck"

DIRECTIONS = ("N", "NO", "O", "ZO", "Z", "ZW", "W", "NW")

# Weergave in het rapport
SHOW_MARKER_TEMPERATURES = True
PHOTOS_PER_PAGE = 2

# Checklist meetomstandigheden (sleutel, label, soort invoer)
CHECKLIST = [
    ("stook", "Woning vooraf op 20 °C", "vrij:sinds de vorige avond,kort voor de scan,nee"),
    ("nachtverlaging_uit", "Nachtverlaging uitgeschakeld", "janee"),
    ("binnendeuren_open", "Binnendeuren open", "janee"),
    ("wind", "Wind bij de woning (eigen waarneming)", "keuze:windstil,zwak,matig,krachtig"),
    ("bewolking", "Bewolking", "keuze:onbewolkt,half bewolkt,bewolkt"),
    ("gevel_droog", "Gevel droog (geen regen of dauw)", "janee"),
]

# Rapport in grote letter (één beeld per pagina). Werkt wel, maar staat voorlopig uit in het venster.
SHOW_LARGE_PRINT_OPTION = False

# Huischeck (duurzame.tools): werkt, maar staat voorlopig uit in het venster (sleutel nog niet geregeld).
SHOW_HUISCHECK = False

# Updates: GitHub-repository met releases (zie updater.py). Wordt het later een andere bron, pas dit dan aan.
UPDATE_REPO = "EC-LV/ec-lv-warmtescan"
