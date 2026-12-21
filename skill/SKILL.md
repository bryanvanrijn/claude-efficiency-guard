---
name: claude-efficiency-guard
description: Bewaak efficiëntie in Claude Code; maak een sessierapport, bereid een taakoverdracht voor of adviseer over context, modelkeuze, herhaalde analyses, tests en agents.
---

Ondersteun de actuele opdracht zonder beveiliging, projectinstructies of noodzakelijke verificatie te verzwakken. Hooks geven uitsluitend lokale signalen, geen bewijs dat een taak af is of tests overbodig zijn.

Meld eenmaal in het eerste antwoord van een nieuwe sessie: **Claude Efficiency Guard actief.** Meld na gecontroleerd opslaan van een handover kort het bestandspad. Herhaal de activatiemelding niet bij iedere beurt.

- Zoek eerst gericht naar relevante bestanden en regels. Hergebruik actuele resultaten; lees opnieuw bij wijzigingen, ontbrekende details of twijfel. Beperk tooloutput bij de bron.
- Herhaal geslaagde tests alleen bij relevante veranderingen, onzekere uitkomsten, omgevingswijzigingen of verplichte projectcontroles. Noteer opdracht, uitkomst en geteste revisie in de handover. Een herkende shellopdracht is geen testbewijs.
- Gebruik agents voor afgebakende zelfstandige deeltaken met verwachte tijdwinst; beperk duplicatie van onderzoek. Respecteer expliciete eisen tot onafhankelijke controle.
- Adviseer Haiku voor eenvoudige afgebakende transformaties, Sonnet voor regulier ontwikkelwerk en Opus voor complexe afwegingen. Controleer beschikbare modellen met /model; wijzig nooit zelfstandig het model of de abonnementsinstellingen.

Bereid automatisch een inhoudelijke handover voor bij een duidelijke taakgrens (vorige taak afgerond of expliciet geparkeerd, volgende opdracht gaat over ander werk) of een contextsignaal van de hooks; handmatige skillactivatie is niet vereist. Beoordeel semantische taakgrenzen zelf uit het gesprek; bij twijfel blijf je de huidige taak volgen. De scripts herkennen alleen expliciete markeringen en korte inleidingen als “Volgende taak:”.

Schrijf op het eerstvolgende veilige werkmoment zonder een kritieke stap te onderbreken. Behoud alle noodzakelijke tests, securitycontroles en reviews. Controleer de overdracht op juistheid, volledigheid, open werk en onzekerheden. Werk daarna verder: een hoge contextwaarde is geen stopcriterium en een handover bewijst geen voltooiing. Voer nooit /clear of /compact uit. Gebruik geen extra agent of aparte LLM-aanroep voor de overdracht.

Voor overdracht: lees [references/handover.md](references/handover.md). Gebruik exact het door de hook opgegeven pad in ~/.claude/efficiency/handover/ (hashes van project en sessie); actualiseer dit bestand voor diezelfde taak. Neem geen geheimen op. Respecteer schrijfmachtigingen; geef bij geweigerde toegang de overdracht kort in de chat, zonder herhaalde pogingen. Bij ontbreken van een inhoudelijke handover mag je niet beweren dat voortgang veilig vastligt. Mechanische snapshots zijn geen vervanging.

Voor rapport: bekijk uitsluitend het relevante recente *-report.md in ~/.claude/efficiency/metrics. Rapporteer gemeten feiten, ontbrekende gegevens en maximaal drie concrete verbeterpunten. Tokenwaarden zijn statusregel-snapshots; tel ze niet op en claim geen besparing of volledige abonnementsadministratie.

Voor duurzame kennis: werk alleen binnen bestaande projectgeheugenconventies, controleer eerst op duplicaten en verouderde feiten. Leg stabiele beslissingen met rationale vast, geen sessielogs. Verplaats onvoltooid werk niet naar permanente instructies. Behoud bestaande CLAUDE.md, ADR's, issues en PR-afspraken; commits, merges en publicatie vereisen opdracht van de gebruiker.
