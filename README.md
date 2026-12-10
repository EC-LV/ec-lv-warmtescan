# EC-LV Warmtescan

Windows-programma voor de energiecoaches van Energy Common Leidschendam-Voorburg. Het maakt van radiometrische FLIR-foto's (getest op het formaat van de E-serie, zoals de FLIR E8xt) een uniform warmtescanrapport in PDF en Word.

Interne tool van Energy Common Leidschendam-Voorburg; niet bedoeld voor gebruik daarbuiten. Alle rechten voorbehouden.

## Installeren op Windows 10/11

1. Pak de zip uit: klik met rechts op de zip en kies *Alles uitpakken…*.
2. Open de uitgepakte map en dubbelklik op **`Installeren.bat`**. Toont Windows een beveiligingsvraag, kies dan *Uitvoeren* (of *Meer info › Toch uitvoeren*).
3. Er opent een zwart venster dat 6 stappen doorloopt. De eerste keer duurt dat een paar minuten, want Python en de onderdelen worden gedownload; internet is dus nodig. Beheerdersrechten zijn niet nodig.
4. Na *Klaar!* staat er een icoon **EC-LV Warmtescan** op het bureaublad en in het Startmenu.

Het script doet het volgende:

- Het zoekt Python 3.10–3.13. Is dat er niet, dan installeert het Python 3.12, alleen voor deze gebruiker (via winget, anders via python.org).
- Het zet het programma met een eigen Python-omgeving in `%LOCALAPPDATA%\Programs\EC-LV Warmtescan`.
- Het maakt de snelkoppelingen en meldt het programma aan bij *Instellingen › Apps*.

**Bijwerken:** het programma kijkt bij het starten hooguit eens per dag of er een nieuwe versie is (uit te zetten in *Instellingen*), en via *Help › Controleren op updates…*. Kies *Nu bijwerken*: het programma downloadt de nieuwe versie, controleert het controlegetal, sluit af, werkt bij en start opnieuw. Handmatig kan ook: pak een nieuwe versie uit en start daar opnieuw `Installeren.bat`. Projecten, rapporten en instellingen blijven staan.

**Logo:** het logo en icoon van EC-LV staan niet in deze repository. Ze zitten alleen in de interne installatie-zip (`warmtescan/assets/branding/`) en worden bij de eerste installatie bewaard in `%LOCALAPPDATA%\EC-LV Warmtescan\branding`. Updates van GitHub laten ze staan. Zonder logo zet het rapport de naam van de organisatie als tekst op die plek.

**Verwijderen:** via *Startmenu › EC-LV Warmtescan verwijderen* of *Instellingen › Apps*. Projecten en Python zelf blijven staan.

**Problemen:**

- Het logbestand van de installatie staat in `%TEMP%\ec-lv-warmtescan-installatie.log`.
- Fouten tijdens het gebruik komen in `%LOCALAPPDATA%\EC-LV Warmtescan\warmtescan.log`, en het programma toont er een melding van.
- `starten-met-foutmeldingen.bat` in de installatiemap start het programma met een zichtbaar venster.

## Gevelrichting in stap 3

Naast de kompasknoppen staat het bovenaanzicht van de woning met de gevelrichtingen, als dat in stap 1 is opgehaald. Klik erop voor een grotere weergave. De buitengevels volgens de BAG staan vet op de knoppen. Kies je een richting die meer dan één stap afwijkt van alle BAG-gevels, dan geeft stap 5 een oranje melding.

## Huischeck (voorlopig uit)

De koppeling met de Huischeck van duurzame.tools werkt, maar staat voorlopig uit omdat de sleutel nog niet geregeld is. Zet `SHOW_HUISCHECK = True` in `protocol.py` om hem weer te tonen.

## Telefooncamera Thermal Master P1

Naast de FLIR E8xt leest het programma ook de bestanden van de Thermal Master P1 (app Temp Master/Xtherm): `P1_JJMMDD_UUMMSS_xxx.jpg`.

- Het bestand bevat de temperatuur van elk beeldpunt (160×120). Het programma rekent die zelf om met emissiviteit 0,95 en de gemeten temperatuur; de instellingen in de app tellen niet mee.
- De P1 heeft geen gewone camera. Daarom staat er in het rapport geen foto naast het warmtebeeld.
- Het rapport krijgt een kanttekening dat kleine details minder scherp te zien zijn.
- De opnametijd komt uit de telefoon en is dus al Nederlandse tijd.
- Getest met bestanden van één P1. Andere Thermal Master- of InfiRay-modellen werken waarschijnlijk ook, maar zijn niet getest.

Kopieer de bestanden met een kabel van de telefoon naar de pc, niet via WhatsApp of mail: dan gaan de meetgegevens verloren.

## Werkwijze in vijf stappen

1. **Huis en meting.** Kies *Bestand › Beelden importeren* en wijs de SD-kaart of een map aan. Het programma verdeelt de beelden per huis (nieuw huis bij meer dan 45 minuten tussen twee opnames). Vul per huis het adres in. Daarna vul je de gemeten buiten- en binnentemperatuur en de checklist in.
2. **Beelden kiezen.** Alle beelden staan al in de vaste kleurschaal. Vink aan wat in het rapport komt. Per beeld zie je de controles, zoals de opnametijd ten opzichte van de zonsopkomst. Binnen of buiten herkent het programma zelf; je kunt dat aanpassen.
3. **Beelden beschrijven.** Per beeld vul je de plek, de bevinding en de beoordeling in, met een toelichting en eventueel een advies. Met een klik zet je een genummerd meetpunt, met een rechtsklik haal je het weg. De temperatuur onder de cursor staat onder het beeld.
4. **Samenvatting.** Hier schrijf je de conclusie, het advies en eventueel een aanvulling op de vaste inleiding.
5. **Controle en rapport.** Dit tabblad toont alle opmerkingen. Rode punten moeten eerst worden opgelost; waarschuwingen komen in de technische bijlage. Met *Rapport maken* krijg je een PDF en een Word-bestand in de map `rapport` van het project.

Elk huis krijgt een eigen projectmap, `JJJJ-MM-DD_Adres_Initialen`. Daarin staan `project.json`, de originele camerabestanden en de rapporten. De opslagmap stel je in via *Bestand › Instellingen*. Standaard is dat `Documenten\EC-LV Warmtescans`. Een gesynchroniseerde Google Drive-map kan hier later ook.

## Nieuw in 0.2

- **Referentiepunt per beeld.** Kies één meetpunt als referentie, bijvoorbeeld een gewoon stuk muur. Bij de andere punten staat dan het verschil ("+2,3 °C t.o.v. ref.").
- **Meetpunten op de gewone foto.** Het programma gebruikt de uitlijning die de camera opslaat. Op 4 eigen E8xt-bestanden komt die exact overeen met FLIR Tools. Een stippellijn toont welk deel van de foto het warmtebeeld beslaat.
- **Kompasroos per beeld.** Je geeft aan naar welke van de 8 richtingen de gevel kijkt; voor een hoekopname mogen het er 2 zijn. Beelden met hetzelfde plek-label krijgen automatisch dezelfde richting. In het rapport staat een kompasroos met de windpijl van dat moment.
- **Weergegevens.** Stap 1 › *Woning- en weergegevens ophalen* haalt het weer op van de dag ervoor tot en met de scanochtend. Dat komt van Open-Meteo: modeldata, geen sleutel nodig, alleen datum en gemeentecoördinaten worden verstuurd. Het programma geeft een oordeel (gunstig, redelijk of ongunstig) en kanttekeningen per gevel, zoals wind op de gevel of zon de vorige middag buiten het seizoen. De grenswaarden staan in `protocol.py`; een deel komt uit NEN-EN 13187 / BRE 176, de rest is een EC-LV-voorstel.
- **Seizoenscontrole.** Buiten december tot en met februari geeft het programma een waarschuwing.
- **Woninggegevens.** Via PDOK haalt het programma de BAG-gegevens op: bouwjaar, pandcontour en de buitengevels met hun richting (gemene muren met buren vallen weg). Daarbij hoort een luchtfoto met de gevels voor het voorblad. Met een vinkje komt daar optioneel de Huischeck van duurzame.tools bij, voor energielabel en monumentstatus. Die vraagt een sleutel: *Bestand › Sleutel Huischeck*.
- **Daglichtcontrole (indicatief).** Is de gewone foto helder terwijl de klok "ruim voor zonsopkomst" zegt, dan meldt het programma dat.
- **Programma groter.** *Beeld › Groter (125%)* of *Groot (150%)* vergroot het hele venster: tekst, knoppen en beelden. Het programma herstart daarvoor en opent het project weer. Op een laptopscherm (1920×1080) past 150% net. Het rapport verandert hierdoor niet.
- **Instellingen** (*Bestand › Instellingen…*, Ctrl+,): pauze waarna een nieuw huis begint (standaard 45 minuten), cameraklok, standaardplaats, opslagmap, Huischeck-sleutel en grootte van het programma. Bij het importeren kun je de pauze ook direct aanpassen; de verdeling in huizen verandert dan meteen mee.
- **Foto naast het warmtebeeld.** In stap 2 en 3 staat bij elk warmtebeeld ook de gewone foto, zonder te hoeven klikken.
- **Kanttekeningen voor deze scan.** Waren de omstandigheden niet ideaal, dan staat dat op het voorblad (korte melding) en in een opvallend kader boven de samenvatting. Het programma geeft daarbij aan wat de omstandigheden betekenen voor de uitkomst. Dit geldt bij ongunstig weer, wind vanaf 4 m/s (oordeel 'redelijk'; vanaf 7 m/s 'ongunstig'), een woning die niet de hele nacht warm was, een binnen-buitenverschil kleiner dan 10 °C, of beelden die na zonsopkomst zijn gemaakt. Bij elk beeld dat na zonsopkomst is gemaakt staat ook een eigen kanttekening.
- **Waarschuwing vóór het rapport.** Bij wind vanaf 4 m/s staat in stap 5 een oranje melding. Waren de omstandigheden niet ideaal, dan vraagt het programma bij *Rapport maken* eerst om bevestiging en toont het de redenen.
- *Bestand › Verbindingen testen* laat zien welke externe bronnen bereikbaar zijn.

Alle opgehaalde gegevens worden in het project bewaard. Een rapport kun je daarna opnieuw maken zonder internet en het blijft gelijk.

**Let op:** de koppelingen met Open-Meteo, PDOK en Huischeck zijn gebouwd volgens hun documentatie, maar konden in de ontwikkelomgeving niet live worden getest. De eerste test gebeurt op een Windows-pc met internet. Het KNMI stopt eind 2026 met de oude scriptdienst; een koppeling met het nieuwe KNMI Data Platform (gratis sleutel, echte stationsmetingen) kan later worden toegevoegd.

## Cameraklok

De E8xt slaat de tijdzone op als UTC+0, terwijl de klok met de hand op de wandklok wordt gezet. Het programma weet daardoor niet vanzelf welke tijd bedoeld is. Advies: zet de cameraklok op Nederlandse wintertijd en laat hem het hele jaar zo staan. Het programma rekent in de zomer zelf om naar zomertijd. Staat de klok anders, kies dan in stap 1 bij *Cameraklok staat op* de juiste optie. De opnametijden en de controle op zonsopkomst passen zich direct aan.

## Wat het programma vastlegt (protocol)

Het protocol staat in `warmtescan/protocol.py` en is in de exe ingebakken. Het omvat de emissiviteit, de kleurschalen, het palet, de drempels en de checklist. Wijzig dit alleen na een groepsbesluit en verhoog dan `PROTOCOL_VERSION`. Het versienummer komt in de voettekst van elk rapport.

Alle temperaturen worden opnieuw berekend uit de ruwe meetwaarden. Daarbij gebruikt het programma emissiviteit 0,95 en de gemeten buiten- of binnentemperatuur als gereflecteerde temperatuur. Wat er op de camera stond, maakt dus niet uit. De kleuren zijn temperatuur-lineair: dezelfde kleur betekent in elk beeld dezelfde temperatuur.

De vaste rapportteksten staan in `warmtescan/texts.py`: inleiding, uitleg, valkuilen, beperkingen, bevindingen en beoordelingen.

## Nieuwe versie uitbrengen

1. Verhoog `APP_VERSION` in `warmtescan/version.py` en push naar `main`. `.github/workflows/tests.yml` draait dan de tests.
2. Maak de zip `ec-lv-warmtescan-<versie>.zip` (zonder logo, met een map `ec-lv-warmtescan-<versie>` erin) en `SHA256SUMS.txt` (`sha256sum ec-lv-warmtescan-<versie>.zip > SHA256SUMS.txt`).
3. Op GitHub: *Releases › Draft a new release*, tag `v<versie>` op `main`, titel `EC-LV Warmtescan <versie>`. Voeg precies die twee bestanden toe; de namen moeten zo blijven. De releasetekst ziet de coach in de updatemelding. Niet als *Pre-release* markeren.

Het adres van de repository staat in `warmtescan/protocol.py` (`UPDATE_REPO`).

## Controle van de meetwaarden

- `tools/valideer_tegen_exiftool.py` vergelijkt de FLIR-lezer met ExifTool. Bij 7 openbare voorbeeldbestanden van 6 cameramodellen waren de ruwe waarden en de instellingen identiek. Bij de FLIR E40 berekent het programma op de camerasport 20,92 °C; de camera zelf toont 20,9 °C.
- `tests/` bevat basistests met synthetische bestanden: `python -m pytest`.
- Gecontroleerd met 4 originele bestanden van de eigen E8xt. De 8 meetpunten die FLIR Tools in die bestanden had opgeslagen, kwamen tot op 0,06 °C overeen met de berekening van het programma.
