# Claude Efficiency Guard 0.2.0

In het eerste antwoord van een nieuwe Claude-sessie verschijnt eenmaal **Claude Efficiency Guard actief.** Na gecontroleerd opslaan meldt Claude kort het pad van de handover. De statusregel blijft daarnaast zichtbaar.

Globale, lokale efficiencytoolkit voor Claude Code op Windows 11 met PowerShell en Python 3.10+. Geen extra Python-pakketten, LLM-aanroepen of externe telemetrie.

## Installeren

Sluit actieve Claude Code-sessies voor configuratiewijzigingen. Open PowerShell in deze pakketmap:

```powershell
.\install.ps1
# Optioneel: echte context- en gebruiksgegevens via een eigen statusregel:
.\install.ps1 -EnableStatusLine
# Verwijderen vanuit de oorspronkelijke pakketmap:
.\uninstall.ps1
```

Kies één installatievariant. De installer weigert een bestaande installatie of statusregel te overschrijven. Met `-Python 'C:\pad\python.exe'` kies je een vaste interpreter. `-ClaudeHome 'C:\tijdelijk\claude'` ondersteunt een proefinstallatie. Python moet beschikbaar blijven op het tijdens installatie gebruikte pad. Claude Code op Windows gebruikt voor deze command hooks Git Bash; controleer dat Git for Windows beschikbaar is. Er worden geen machtigingen of sandboxinstellingen gewijzigd.

De installer maakt vooraf een back-up van settings.json en CLAUDE.md onder ~/.claude/efficiency-backups, voegt hookgroepen samen en voegt één herkenbaar instructieblok toe. Projectbestanden blijven onaangeraakt. Start Claude Code opnieuw en controleer /hooks en /claude-efficiency-guard. Instellingen met JSON-commentaar worden geweigerd in plaats van herschreven. Gelijktijdig handmatig wijzigen van configuratie tijdens installatie wordt niet ondersteund.

## Wat werkt automatisch

- SessionStart en UserPromptSubmit instrueren Claude om duidelijke inhoudelijke taakgrenzen te beoordelen en automatisch een handover te schrijven. Het script herkent `[nieuwe-taak]`, `[new-task]` en inleidingen als “Volgende taak:”; overige semantische beoordeling gebeurt in de bestaande modelbeurt, zonder aparte LLM-aanroep.
- PreToolUse adviseert bij herhaalde Read-ranges met gelijke metadata, eerder uitgevoerde shellopdrachten en veel gebruikte agents. Alle tools blijven toegestaan; bestaande permissionregels blijven beslissen.
- PostToolUse registreert observaties. Shellopdrachten, edits en agentresultaten wissen de leescache uit voorzorg. Alleen directe toolcalls zijn zichtbaar; de dekking is niet volledig.
- Stop, PreCompact en SessionEnd bewaren een mechanisch overzicht en rapport. Bij hoge context vragen UserPromptSubmit of PostToolUse automatisch om een inhoudelijke handover. Als het signaal pas bij Stop beschikbaar is, of een eerder aangevraagde overdracht nog niet is geschreven, mag de hook eenmaal voortzetting vragen. Een actieve Stop-vervolgronde geeft nooit opnieuw dit verzoek; bekende achtergrondtaken stellen het verzoek uit. Na een Write/Edit-poging op het handoverpad volgt geen Stop-herhaling, ook bij geweigerde toegang. PreCompact garandeert geen nieuw handoverbestand: het contextsignaal is bedoeld om eerder voor te bereiden.
- De optionele statusregel toont aangeleverde context- en limietpercentages. Metingen zijn maximaal 120 seconden geldig en gebonden aan het gemeten project. Vanaf 75% volgt één handoveraanvraag per hoge-contextperiode; een nieuwe periode kan pas ontstaan nadat context onder 65% is geweest. Handovers vallen niet onder de limiet voor gewone efficiencyadviezen.

Zonder eigen statusregel blijven context en tokengegevens onbekend. Een bestaande statusregel wordt behouden; automatische meting ervan is dan niet geïntegreerd. Rapporten verschijnen onder ~/.claude/efficiency/metrics/<gehashte-sessie>-report.md. De SQLite-database bewaart per sessie en project observaties; verschillende sessies delen geen leescache. Geen prompts, bronbestanden, shellcommando's of transcripties worden opgeslagen; bestands- en commando-identiteiten zijn hashes. De database bevat wel model- en gebruiksmetadata. Lokale OS-toegangsrechten blijven van toepassing.

## Wat Claude inhoudelijk doet

Een inhoudelijke handover wordt automatisch voorbereid bij een duidelijke taakgrens of recent hoog contextsignaal; handmatige skillactivatie is niet vereist. Claude schrijft vanuit de actuele sessiekennis naar ~/.claude/efficiency/handover/<projecthash>-<sessiehash>.md. Verschillende taken blijven als afzonderlijke secties behouden. De overdracht bevat doel, wijzigingen/bestanden, testopdrachten en uitkomsten, open werk, onzekerheden en volgende stap. De hooks vervaardigen geen inhoud en een bestaand bestand bewijst geen kwaliteit of voltooiing.

Kwaliteit blijft leidend: schrijven op een veilig werkmoment, geen onderbreking van kritieke stappen, geen overgeslagen tests, securitycontroles of reviews, daarna verder met de opdracht. Claude controleert juistheid en volledigheid. Bij twijfel geen taak afbreken. Schrijfmachtigingen blijven gelden; bij geweigerde toegang geeft Claude de overdracht kort in de chat zonder herhaalde pogingen. Nooit automatisch /clear of /compact. Het schrijven gebruikt normale modeltokens en soms één extra werkronde; er worden geen afzonderlijke LLM-aanroepen voor detectie of samenvatting gestart. De uitvoering blijft afhankelijk van modelgedrag en schrijfrechten.

Gebruik `/claude-efficiency-guard` optioneel voor uitgebreidere begeleiding of een sessiebeoordeling. De skill ondersteunt ook modeladvies, gericht lezen, testafwegingen en duurzame projectkennis. Projecteisen en noodzakelijke verificatie blijven gelden. Automatisch gedrag is uit te schakelen met `auto_handover: false` in config.json; herstart daarna bestaande sessies.

Voor een taakgrens typ je bijvoorbeeld: `[nieuwe-taak] De vorige wijziging is klaar; hierna wil ik de facturatiemodule aanpassen.` Claude moet open werk controleren en een inhoudelijke handover opslaan voordat /clear wordt geadviseerd. De toolkit wist nooit context, verandert geen model, commit of merge en past geen broncode aan om tokens te besparen. Nieuwe sessies laden handovers niet blind automatisch.

## Configuratie en onderhoud

~/.claude/efficiency/config.json bevat contextdrempel (75%), agentdrempel (4), maximum unieke adviezen (6 per sessie) en bewaartermijn (30 dagen). Oude metriekrecords en rapporten worden bij volgende hookactiviteit opgeruimd. Handovers en configuratieback-ups blijven behouden en vragen handmatige opruiming. Configuratiefouten of hookfouten blokkeren het werk niet; een korte fout verschijnt op stderr. De tool leest maximaal 1 MiB hookinvoer en verricht geen volledige repository- of transcriptiescan. Bestandsmetadata kan inhoudswijzigingen missen: een gelijk signaal is nooit bewijs dat herlezen overbodig is.

Uninstall verwijdert uitsluitend eigen exacte hookgroepen, het ongewijzigde instructieblok en ongewijzigde pakketbestanden. Gewijzigde bestanden, nieuwe gebruikersinstellingen, back-ups, metrics en handovers blijven staan. Gebruik de volledige back-up alleen voor expliciet herstel: terugzetten kan latere instellingen ongedaan maken. Voor herinstallatie moeten behouden installatiebestanden eerst handmatig worden verplaatst; de installer weigert daar overheen te schrijven.

## Verifiëren

```powershell
python -m unittest -v test_guard.py
```

Testdekking: adviserend protocol, cache-invalidering, sessiescheiding bij gelijktijdige hooks, ontbrekende gebruiksgegevens, snapshots zonder dubbeltelling, ongeldige invoer, installatieconflicten en behoud van gebruikerswijzigingen bij uninstall. Een echte interactieve Claude-sessie is nog nodig om hooklevering in jouw client te bevestigen; de tests gebruiken representatieve JSON-payloads en tijdelijke configuratiemappen.

## Bronnen en meetgrenzen

Interfaces gecontroleerd op 21 december 2026; lokaal aangetroffen Claude Code 2.1.280. De online documentatie kan nieuwere optionele velden beschrijven. Alleen beschikbare waarden worden getoond.

- https://code.claude.com/docs/en/hooks — command hooks, JSON-stdin en additionalContext.
- https://code.claude.com/docs/en/statusline — context_window, cost en optionele rate_limits.
- https://code.claude.com/docs/en/skills — persoonlijke skills en frontmatter.

Tokengegevens zijn aangeleverde momentopnamen, geen onafhankelijk gemeten besparing en geen volledige verbruiksadministratie van alle agents. De toolkit telt snapshots niet op. Kosten zijn Claude Code-schattingen, geen facturen. Limietpercentages verschijnen alleen wanneer Claude Code ze aanlevert; geen schatting van resterende aantallen prompts of tokens.
