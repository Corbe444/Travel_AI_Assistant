"""Static, fictional catalogue content, separate from generation and persistence.

Place and airport names provide geographic context only. No flight, hotel or
activity listed here represents a real service, schedule, offer or reservation.
Prices are EUR: per passenger/leg, per room/night and per activity participant.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AirportSpec:
    city: str
    code: str
    name: str


@dataclass(frozen=True)
class Destination:
    country: str
    city: str
    airport: str
    airport_name: str
    timezone: str
    # Flight minutes from MXP, BGY, FCO, BLQ, NAP, respectively.
    flight_minutes: tuple[int, ...]
    district: str
    hotel_theme: str
    # Name and geographically specific description, in ACTIVITY_PROFILES order.
    activities: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class HotelProfile:
    name: str
    stars: int
    capacity: int
    base_price: int
    description: str


@dataclass(frozen=True)
class ActivityProfile:
    category: str
    audience: str
    hour: int
    minute: int
    duration: int
    min_price: int
    max_price: int


COUNTRIES = (("IT", "Italia"), ("ES", "Spagna"), ("FR", "Francia"),
             ("PT", "Portogallo"), ("GR", "Grecia"))

ORIGINS = (
    AirportSpec("Milano", "MXP", "Milano Malpensa"),
    AirportSpec("Bergamo", "BGY", "Bergamo Orio al Serio"),
    AirportSpec("Roma", "FCO", "Roma Fiumicino"),
    AirportSpec("Bologna", "BLQ", "Bologna Guglielmo Marconi"),
    AirportSpec("Napoli", "NAP", "Napoli Capodichino"),
)

HOTEL_PROFILES = (
    HotelProfile("Nido", 2, 2, 48, "Camere essenziali con bagno privato, deposito bagagli e check-in dalle 14; soluzione per coppie attente al budget."),
    HotelProfile("Casa", 3, 4, 76, "Camere familiari con letto matrimoniale e due letti singoli; colazione semplice e angolo giochi interno."),
    HotelProfile("Atelier", 3, 1, 84, "Camere singole silenziose con scrivania e biblioteca condivisa; pensato per chi viaggia da solo."),
    HotelProfile("Terrazza", 4, 3, 135, "Camere triple con salottino, colazione regionale e terrazza; ascensore e reception fino a tarda sera."),
    HotelProfile("Dimora", 5, 2, 225, "Suite per due con area benessere su prenotazione, biancheria di pregio e servizio colazione in camera."),
)

ACTIVITY_PROFILES = (
    ActivityProfile("culture", "Adulti, coppie e curiosi di storia; percorso a piedi con soste frequenti.", 9, 30, 90, 0, 0),
    ActivityProfile("culture", "Appassionati d'arte e ragazzi dai 12 anni; visita al coperto a ritmo tranquillo.", 11, 0, 120, 18, 35),
    ActivityProfile("culture", "Piccoli gruppi e adulti interessati all'artigianato; esperienza pratica per principianti.", 14, 0, 90, 22, 45),
    ActivityProfile("food", "Viaggiatori curiosi di cucina locale; degustazione con allergeni da verificare prima della visita.", 12, 0, 90, 12, 28),
    ActivityProfile("food", "Coppie e gruppi di amici adulti; laboratorio conviviale e assaggi serali.", 19, 0, 120, 35, 65),
    ActivityProfile("nature", "Famiglie e fotografi; passeggiata facile all'aperto, scarpe comode consigliate.", 8, 0, 90, 0, 0),
    ActivityProfile("nature", "Adulti e ragazzi dai 10 anni con autonomia nel cammino; portare acqua e protezione solare.", 10, 0, 180, 20, 40),
    ActivityProfile("relax", "Tutte le età, coppie e famiglie; nessuna preparazione fisica richiesta.", 16, 0, 60, 0, 0),
    ActivityProfile("relax", "Adulti in cerca di tranquillità; attività lenta con sedute e pause.", 17, 30, 75, 8, 20),
    ActivityProfile("sport", "Adulti e ragazzi dai 14 anni abituati alla bicicletta; casco previsto, percorso non agonistico.", 9, 0, 120, 18, 32),
    ActivityProfile("sport", "Adulti di qualsiasi livello; mobilità dolce e respirazione, senza esercizi ad alto impatto.", 7, 30, 60, 8, 18),
    ActivityProfile("entertainment", "Adulti e ragazzi dai 12 anni; spettacolo serale con posti a sedere.", 20, 30, 90, 15, 35),
    ActivityProfile("entertainment", "Famiglie con bambini dai 6 anni; gioco collaborativo senza competizione a tempo.", 15, 0, 90, 10, 25),
    ActivityProfile("adventure", "Adulti e ragazzi dai 16 anni; piccoli gruppi, sforzo moderato e attrezzatura prevista.", 10, 30, 120, 25, 55),
    ActivityProfile("adventure", "Adulti con buona mobilità; salite o gradini, scarpe con suola aderente consigliate.", 18, 0, 90, 18, 38),
)

DESTINATIONS = (
    Destination("IT", "Venezia", "VCE", "Venezia Marco Polo", "Europe/Rome", (65, 60, 70, 55, 80), "Cannaregio", "Laguna", (
        ("Venezia dei mercanti", "Da campo San Giacomo di Rialto alle calli di San Polo si leggono insegne, pozzi e facciate dei fondachi. Il racconto segue gli scambi della Serenissima, evitando gli accessi ai monumenti a pagamento."),
        ("Pittura e luce sul Canal Grande", "Percorso didattico dedicato alla pittura veneziana tra Dorsoduro e il contesto delle Gallerie dell'Accademia. Riproduzioni e schede aiutano a distinguere pigmenti, prospettive e riflessi sull'acqua."),
        ("Taccuino di carta veneziana", "In una bottega simulata di Cannaregio si cuce a mano un piccolo quaderno e si sperimenta la carta marmorizzata. Ogni partecipante porta via il proprio campione, senza uso di forni o solventi."),
        ("Sapori del mercato di Rialto", "Passeggiata tra i banchi di Rialto con lettura della stagionalità lagunare e assaggi di cicchetti. Si confrontano verdure delle isole e preparazioni di pesce; sono previsti esempi vegetariani."),
        ("Cicchetti in cucina", "Laboratorio serale ispirato ai bacari: si compongono piccoli assaggi su pane e polenta con ingredienti stagionali. Il gruppo prepara tre abbinamenti e discute la tradizione dell'aperitivo veneziano."),
        ("Risveglio alle Zattere", "Cammino fotografico lungo le Zattere osservando il canale della Giudecca nella luce mattutina. Soste sui riflessi, sulle bricole e sugli uccelli della laguna, senza imbarcazioni."),
        ("Orti e sentieri di Sant'Erasmo", "Escursione simulata tra gli orti di Sant'Erasmo e gli argini affacciati sulla laguna nord. Si riconoscono colture e ambienti salmastri; il programma comprende tempi di trasferimento acqueo indicativi."),
        ("Pausa ai Giardini della Biennale", "Un'ora distesa nei viali pubblici dei Giardini, tra alberi ombrosi e affacci sul bacino di San Marco. Lettura libera e osservazione del paesaggio, senza ingresso ai padiglioni espositivi."),
        ("Acquerello sul rio", "Seduta tranquilla su un affaccio di Cannaregio per disegnare ponti e riflessi con acquerelli ad acqua. Materiali leggeri e sgabelli sono previsti; non serve esperienza artistica."),
        ("Lido su due ruote", "Giro ciclistico simulato al Lido tra viali residenziali e lungomare, lontano dalle calli del centro storico dove non si pedala. Soste brevi sulla storia balneare e rientro al punto di partenza."),
        ("Mobilità sul bacino", "Sessione dolce in una zona tranquilla di Sant'Elena con esercizi in piedi e respirazione. Si alternano allungamenti leggeri e pause guardando il bacino, senza pratica sulle passerelle trafficate."),
        ("Racconti di maschere", "Piccolo spettacolo simulato al coperto ispirato ai personaggi della commedia dell'arte veneziana. Le scene spiegano il ruolo delle maschere con brevi interventi narrati e musica acustica."),
        ("Caccia ai leoni di pietra", "Gioco per famiglie tra campi di Castello cercando leoni, stemmi e vere da pozzo. Una mappa illustrata propone indizi visivi e pause; il percorso non richiede ingressi museali."),
        ("Pagaia nella laguna quieta", "Introduzione simulata al kayak in un tratto riparato della laguna, con briefing a terra e pratica di equilibrio. Giubbotto previsto; percorso e uscita dipendono da vento, maree e capacità del gruppo."),
        ("Ponti e orientamento a Castello", "Piccola esplorazione guidata con mappa tra i ponti meno frequentati di Castello. Si imparano riferimenti urbani e lettura dei rii affrontando gradini e cambi di direzione, senza entrare in aree private."),
    )),
    Destination("IT", "Palermo", "PMO", "Palermo Falcone Borsellino", "Europe/Rome", (100, 100, 70, 90, 60), "Kalsa", "Zagara", (
        ("Strati di storia ai Quattro Canti", "Dai Quattro Canti a piazza Pretoria si osservano facciate barocche e tracce della città medievale. Il percorso racconta l'incontro di culture arabe, normanne e spagnole attraverso dettagli visibili dalla strada."),
        ("Mosaici e geometrie normanne", "Visita didattica simulata sul patrimonio arabo-normanno nell'area del Palazzo dei Normanni. Schede illustrate spiegano la costruzione dei mosaici e il dialogo tra decorazioni islamiche e immagini bizantine."),
        ("Stampa di motivi siciliani", "Laboratorio in uno spazio fittizio della Kalsa per incidere un semplice timbro e stampare motivi ispirati alle maioliche. Si lavora su carta con inchiostri ad acqua, adatti anche a chi parte da zero."),
        ("Assaggi a Ballarò", "Esplorazione gastronomica di Ballarò dedicata a panelle, frutta di stagione e profumi delle spezie. Si discutono cotture e ingredienti dello street food, con attenzione a glutine, sesamo e fritture."),
        ("Cucina delle melanzane", "Laboratorio serale per preparare una caponata ispirata alle cucine palermitane. Si confrontano agrodolce, tagli delle verdure e uso dei capperi, poi si condividono piccoli assaggi a tavola."),
        ("Alba al Foro Italico", "Passeggiata sul prato del Foro Italico osservando il porto e il profilo di Monte Pellegrino. L'itinerario pianeggiante alterna fotografia del paesaggio e soste sulla vegetazione costiera."),
        ("Sentieri ai piedi di Monte Pellegrino", "Escursione simulata sui percorsi bassi di Monte Pellegrino tra macchia mediterranea e punti panoramici. Il dislivello è moderato; si evitano tratti esposti e si porta acqua per le soste."),
        ("Ombra a Villa Giulia", "Pausa lenta nei viali geometrici di Villa Giulia tra fontane e agrumi ornamentali. L'incontro lascia tempo a lettura, disegno libero e riposo, senza attività fisica impegnativa."),
        ("Disegnare le cupole della Kalsa", "Sessione di schizzo urbano su un affaccio pubblico della Kalsa per studiare cupole e volumi architettonici. Matite e piccoli taccuini accompagnano esercizi di osservazione da seduti."),
        ("Pedalando sul fronte mare", "Percorso ciclistico simulato lungo i tratti consentiti del waterfront palermitano. Il gruppo procede lentamente con soste per osservare cantieri navali storici e rapporto tra città e porto."),
        ("Risveglio a Villa Trabia", "Mobilità dolce in un angolo tranquillo di Villa Trabia, con rotazioni leggere e respirazione. L'attività usa tappetini e pause frequenti, adattando i movimenti ai principianti."),
        ("Storie di pupi", "Spettacolo simulato ispirato all'opera dei pupi con introduzione ai personaggi cavallereschi. La narrazione mostra come si muovono le marionette e come nasce il ritmo del combattimento scenico."),
        ("Enigmi della Kalsa", "Percorso ludico per famiglie tra piazze e cortili pubblici della Kalsa. Indizi su portali, piante e antichi mestieri compongono una storia da risolvere insieme, con soste all'ombra."),
        ("Costa rocciosa in esplorazione", "Esperienza simulata di orientamento costiero nell'area dell'Addaura su terreno irregolare. Si imparano punti cardinali e lettura della costa, mantenendosi lontani da falesie e accessi non autorizzati."),
        ("Salite panoramiche di Monreale", "Cammino simulato tra scalinate e belvedere pubblici di Monreale con lettura della Conca d'Oro. Il trasferimento è incluso nel tempo indicativo; il percorso evita ingressi religiosi durante le funzioni."),
    )),
    Destination("ES", "Barcellona", "BCN", "Barcellona El Prat", "Europe/Madrid", (100, 105, 110, 105, 115), "Gràcia", "Mosaico", (
        ("Tracce romane nel Gòtic", "Passeggiata tra plaça del Rei e i vicoli del Barri Gòtic cercando mura e segni della Barcino romana. Il racconto distingue strutture antiche e trasformazioni medievali osservabili negli spazi pubblici."),
        ("Colori del modernismo", "Percorso didattico simulato dedicato al modernismo catalano nell'Eixample. Disegni e dettagli di facciata spiegano ceramiche, ferri battuti e forme vegetali senza promettere ingressi agli edifici di Gaudí."),
        ("Mosaico di carta a Gràcia", "Laboratorio manuale in uno studio fittizio di Gràcia per comporre un pannello ispirato al trencadís. Tessere di carta colorata sostituiscono la ceramica, permettendo di sperimentare curve e contrasti in sicurezza."),
        ("Banchi e sapori di Santa Caterina", "Visita gastronomica al contesto del mercato di Santa Caterina con piccoli assaggi di pane, pomodoro e prodotti stagionali. Si osserva il rapporto tra cucina quotidiana e mercati di quartiere."),
        ("Tapas di quartiere", "Laboratorio serale per assemblare tapas vegetali e una salsa romesco ispirata alla tradizione catalana. Il gruppo confronta consistenze, frutta secca e ingredienti locali prima della degustazione condivisa."),
        ("Mattino alla Ciutadella", "Cammino naturalistico nel Parc de la Ciutadella per riconoscere alberi, pappagalli urbani e zone d'acqua. Si segue un percorso pianeggiante con soste fotografiche lontane dalle aree più affollate."),
        ("Sentieri di Collserola", "Escursione simulata sui sentieri bassi di Collserola tra lecci e radure affacciate sulla città. Il programma comprende trasferimenti indicativi e brevi salite, evitando le ore più calde."),
        ("Lettura tra i pini sul mare", "Pausa rilassante lungo un tratto tranquillo del litorale vicino alla Vila Olímpica. Ci si ferma su sedute pubbliche per leggere e ascoltare il mare, senza servizi balneari o consumazioni obbligatorie."),
        ("Taccuino delle piazze di Gràcia", "Passeggiata molto lenta tra piccole piazze di Gràcia con esercizi di scrittura e disegno da seduti. Il tema è la vita di quartiere, dai balconi alle insegne delle botteghe."),
        ("Bici sul litorale", "Uscita ciclistica simulata sui percorsi consentiti tra Vila Olímpica e il fronte mare orientale. Soste su architettura contemporanea e recupero urbano, con velocità moderata e casco previsto."),
        ("Stretching nel verde di Poblenou", "Sessione dolce all'aperto in un'area tranquilla di Poblenou. Esercizi di mobilità delle spalle e delle anche si alternano alla respirazione, senza corsa né attrezzatura pesante."),
        ("Chitarre e racconti catalani", "Spettacolo acustico simulato in una piccola sala di quartiere con racconti sulle feste popolari catalane. Brevi brani e spiegazioni introducono strumenti e ritmi, con pubblico seduto."),
        ("Detective del drago modernista", "Gioco illustrato per famiglie nell'Eixample cercando animali e motivi vegetali sulle facciate. Gli indizi si risolvono dalla strada senza accesso a musei o abitazioni."),
        ("Orientamento sul Montjuïc", "Esperienza simulata di navigazione con mappa nei percorsi pubblici del Montjuïc. Piccoli gruppi individuano punti di controllo affrontando salite moderate e ragionando sui riferimenti del porto."),
        ("Belvedere tra scale e giardini", "Esplorazione simulata delle scalinate e terrazze pubbliche del Montjuïc con soste panoramiche. Si alternano gradini, lettura della topografia e pause, senza arrampicata o ingressi a impianti sportivi."),
    )),
    Destination("ES", "Madrid", "MAD", "Madrid Adolfo Suárez Barajas", "Europe/Madrid", (140, 145, 150, 145, 155), "Las Letras", "Meseta", (
        ("Madrid degli scrittori", "Cammino nel Barrio de las Letras tra iscrizioni, piazze e facciate legate al Secolo d'Oro. Piccole letture introducono Cervantes e la vita teatrale senza visitare abitazioni private."),
        ("Leggere un dipinto al Paseo del Arte", "Attività didattica simulata nell'area del Paseo del Arte dedicata a composizione e simboli della pittura spagnola. Riproduzioni guidano il confronto tra ritratti di corte e scene di vita quotidiana."),
        ("Rilegatura tra le lettere", "In uno spazio fittizio di Las Letras si realizza un quaderno con copertina tipografica. Il laboratorio intreccia storia della stampa madrilena e semplici tecniche di cucitura manuale."),
        ("Mercato di Antón Martín", "Percorso di assaggi ispirato ai banchi di Antón Martín tra olive, formaggi e pane. Si confrontano provenienze regionali e abitudini del pranzo madrileno con piccole porzioni condivise."),
        ("Tortilla in compagnia", "Laboratorio serale per preparare una tortilla di patate e contorni vegetali. Si discutono tagli, cotture e tradizioni domestiche di Madrid prima di una degustazione seduta."),
        ("Alberi del Retiro", "Passeggiata mattutina al Retiro osservando specie ornamentali, ombre e specchi d'acqua. Un piccolo taccuino aiuta a confrontare foglie e cortecce lungo un percorso facile."),
        ("Bosco urbano di Casa de Campo", "Escursione simulata tra pini e lecci di Casa de Campo seguendo sentieri ampi. Si riconoscono tracce di fauna urbana e cambiamenti del paesaggio, con soste e acqua al seguito."),
        ("Pausa nel giardino delle rose", "Ora tranquilla nell'area della Rosaleda del Retiro per leggere e osservare forme e profumi stagionali. In assenza di fioritura l'attenzione si sposta sulle strutture del giardino e sulle alberature."),
        ("Acquerelli sul Manzanares", "Sessione lenta di disegno lungo Madrid Río con viste sui ponti e sui percorsi verdi. Il materiale è previsto e gli esercizi si svolgono da seduti, senza abilità artistiche richieste."),
        ("Pedalare lungo Madrid Río", "Giro ciclistico simulato sui tratti consentiti del corridoio del Manzanares. Si alternano pedalata regolare e soste sul recupero del fiume, rispettando pedoni e attraversamenti."),
        ("Mobilità al Parque del Oeste", "Incontro mattutino di respirazione e allungamento leggero in un prato del Parque del Oeste. Movimenti semplici e pause frequenti rendono la sessione accessibile ai principianti."),
        ("Teatro breve a Lavapiés", "Serata simulata di teatro narrativo in una sala fittizia di Lavapiés. Piccole scene raccontano incontri di quartiere e tradizioni popolari con una breve introduzione al contesto madrileno."),
        ("Mappa segreta di Plaza Mayor", "Caccia agli indizi per famiglie tra Plaza Mayor e vie adiacenti cercando archi, stemmi e numeri curiosi. La soluzione finale ricostruisce una giornata di mercato nella Madrid storica."),
        ("Bussola a Casa de Campo", "Laboratorio simulato di orientamento su sentieri di Casa de Campo usando bussola e mappa semplificata. Squadre piccole trovano punti di controllo senza lasciare le aree pubbliche consentite."),
        ("Colline panoramiche di Vallecas", "Cammino simulato sui rilievi del parco del Cerro del Tío Pío per leggere lo skyline madrileno. Le salite sono brevi ma continue; soste fotografiche aiutano a riconoscere quartieri e catene montuose lontane."),
    )),
    Destination("FR", "Parigi", "CDG", "Parigi Charles de Gaulle", "Europe/Paris", (90, 95, 125, 110, 140), "Batignolles", "Lumière", (
        ("Passaggi coperti parigini", "Passeggiata tra i passaggi coperti dell'area dei Grands Boulevards osservando vetrate e insegne. Il racconto segue la nascita del commercio ottocentesco e delle gallerie pedonali, con accessi subordinati all'apertura."),
        ("Impressioni sulla Senna", "Percorso didattico simulato nell'area del Musée d'Orsay dedicato a luce e pennellata impressionista. Riproduzioni aiutano a confrontare la trasformazione della città e le scene di svago sul fiume."),
        ("Stampa botanica a Batignolles", "Laboratorio in uno spazio fittizio di Batignolles per stampare foglie su carta e creare cartoline. Si sperimentano texture e composizioni ispirate ai giardini parigini con colori ad acqua."),
        ("Sapori di rue Mouffetard", "Passeggiata gastronomica nel contesto di rue Mouffetard tra panetterie e banchi alimentari. Piccoli assaggi introducono crosta del pane, stagionatura dei formaggi e frutta stagionale."),
        ("Galette e tavola francese", "Laboratorio serale di galette salate ispirate alle cucine regionali presenti a Parigi. Il gruppo prepara ripieni vegetali e confronta farine, cotture e abbinamenti prima della cena condivisa."),
        ("Uccelli al Jardin des Plantes", "Cammino mattutino nei viali pubblici del Jardin des Plantes dedicato a uccelli urbani e alberature. Le soste usano schede illustrate; non sono previsti ingressi a serre o collezioni zoologiche."),
        ("Sentieri del Bois de Vincennes", "Escursione simulata sui percorsi facili del Bois de Vincennes tra laghi e boschetti. Si osserva il rapporto tra natura e città con soste per riconoscere habitat e specie comuni."),
        ("Lettura ai giardini del Luxembourg", "Pausa lenta tra sedute e viali del Jardin du Luxembourg per leggere e osservare il paesaggio. Il percorso resta negli spazi pubblici del giardino e non comprende accessi al palazzo."),
        ("Disegnare il Canal Saint-Martin", "Seduta di schizzo urbano lungo il Canal Saint-Martin concentrata su passerelle e chiuse. Materiali leggeri e pause accompagnano esercizi facili di prospettiva e riflessi."),
        ("Bici sulle rive della Senna", "Percorso ciclistico simulato nei tratti consentiti delle rive della Senna. Si pedala a ritmo moderato con soste sui ponti storici e attenzione ai tratti condivisi con i pedoni."),
        ("Risveglio al Parc Martin Luther King", "Sessione di mobilità dolce nel parco di Batignolles tra prati e percorsi alberati. Respirazione e movimenti in piedi si alternano senza corsa né esercizi intensi."),
        ("Chanson in una piccola sala", "Concerto narrato simulato in una sala fittizia del nord di Parigi. Voce e chitarra presentano il rapporto tra chanson e quartieri popolari con brani originali ispirati a quel linguaggio."),
        ("Indizi sulle rive dell'Île Saint-Louis", "Gioco per famiglie sui percorsi pubblici dell'Île Saint-Louis cercando mascheroni, portoni e dettagli delle rive. Una storia illustrata guida il gruppo con soste brevi e nessun ingresso privato."),
        ("Orientamento alle Buttes-Chaumont", "Esperienza simulata con mappa nei percorsi consentiti delle Buttes-Chaumont. Dislivelli e incroci diventano esercizi per leggere quote e punti di riferimento, evitando tratti chiusi."),
        ("Scale e prospettive di Montmartre", "Cammino simulato tra le scalinate pubbliche di Montmartre per esplorare pendenze e scorci. Il gruppo affronta gradini a ritmo moderato con pause sui cambiamenti del paesaggio urbano."),
    )),
    Destination("FR", "Nizza", "NCE", "Nizza Côte d'Azur", "Europe/Paris", (60, 65, 75, 65, 90), "Libération", "Azur", (
        ("Vicoli e colori della Vieux Nice", "Passeggiata nella città vecchia tra facciate ocra, piccole piazze e tracce dell'eredità sabauda. Il percorso osserva persiane, portali e organizzazione delle botteghe senza ingressi a pagamento."),
        ("Colore e luce sulla Riviera", "Incontro didattico simulato sul rapporto tra pittura moderna e paesaggio nizzardo nell'area di Cimiez. Riproduzioni e campioni cromatici spiegano come la luce mediterranea modifica ombre e contrasti."),
        ("Erbario stampato della Riviera", "Laboratorio in uno spazio fittizio di Libération per creare stampe ispirate a foglie d'ulivo e agrumi. Si compone una piccola serie su carta ragionando su forme e colori della costa."),
        ("Aromi del Cours Saleya", "Percorso gastronomico nel contesto del Cours Saleya tra erbe aromatiche, olive e specialità di ceci. Si discutono stagionalità e tradizioni dei mercati con piccoli assaggi selezionati."),
        ("Socca e verdure mediterranee", "Laboratorio serale dedicato a una preparazione ispirata alla socca e a contorni di stagione. Il gruppo confronta consistenze della farina di ceci e cotture delle verdure prima dell'assaggio."),
        ("Mattino sul Paillon", "Cammino naturalistico sulla Promenade du Paillon osservando alberi mediterranei e giochi d'acqua. Percorso facile con soste sul rapporto tra verde urbano e microclima costiero."),
        ("Bosco e panorami al Mont Boron", "Escursione simulata sui sentieri consentiti del Mont Boron tra pini e affacci sulla baia. Si alternano salite moderate e lettura della vegetazione, con acqua e scarpe adatte."),
        ("Pausa nel verde di Cimiez", "Ora tranquilla nei giardini pubblici di Cimiez tra ulivi e percorsi ombreggiati. Lettura e osservazione del paesaggio si svolgono senza visita agli interni dei musei o del monastero."),
        ("Taccuino della Baie des Anges", "Seduta lenta di disegno su un affaccio pubblico della Promenade des Anglais. Si studiano linee della baia, ciottoli e variazioni del cielo con matite e acquerelli ad acqua."),
        ("Pedalata sulla costa nizzarda", "Giro ciclistico simulato lungo i tratti consentiti della pista costiera di Nizza. Ritmo regolare e soste sul paesaggio marino, con attenzione agli attraversamenti pedonali."),
        ("Respirazione sul lungomare", "Sessione dolce in un'area tranquilla del fronte mare con mobilità di collo e spalle. Si alternano esercizi in piedi e pause, evitando attività sulla carreggiata o sulla spiaggia scivolosa."),
        ("Racconti musicali della Riviera", "Spettacolo acustico simulato in una piccola sala fittizia dedicato a viaggiatori e vita sulla costa. Brani originali e narrazione introducono il carattere multiculturale della Riviera."),
        ("Caccia ai colori del porto", "Gioco per famiglie attorno agli spazi pubblici del porto cercando dettagli delle barche e delle facciate. Le prove sono visive e si svolgono lontano dai moli operativi."),
        ("Pagaia in baia riparata", "Introduzione simulata al kayak costiero con briefing a terra e breve uscita in area riparata. Giubbotti previsti; condizioni marine e vento determinano la fattibilità e il percorso."),
        ("Salita alla Colline du Château", "Cammino simulato lungo le scalinate pubbliche della collina del castello con soste sulla baia. Si leggono il porto e la città vecchia dall'alto senza accedere a zone recintate."),
    )),
    Destination("PT", "Lisbona", "LIS", "Lisbona Humberto Delgado", "Europe/Lisbon", (170, 175, 185, 180, 190), "Estrela", "Tejo", (
        ("Alfama tra vicoli e memoria", "Passeggiata tra i vicoli di Alfama osservando azulejos, fontane e cortili visibili dalla strada. Il racconto segue terremoto, ricostruzione e vita di quartiere con soste sulle salite."),
        ("Azulejos come racconto", "Attività didattica simulata sul linguaggio degli azulejos nell'area della Madre de Deus. Riproduzioni illustrano sequenze narrative, motivi geometrici e tecniche di smaltatura senza promettere accessi museali."),
        ("Motivi portoghesi su carta", "Laboratorio in uno studio fittizio di Estrela per progettare un modulo ripetuto ispirato alle piastrelle lisbonesi. Si usano griglie, stencil e colori ad acqua per realizzare una stampa personale."),
        ("Assaggi tra i banchi di Campo de Ourique", "Percorso gastronomico ispirato al mercato di Campo de Ourique con pane, olive e piccoli assaggi dolci. Si confrontano prodotti dell'entroterra e della costa spiegando ingredienti e conservazione."),
        ("Petiscos del Tejo", "Laboratorio serale per comporre petiscos vegetali e una preparazione ispirata alla cucina del Tago. Il gruppo lavora su erbe, legumi e consistenze prima di una degustazione condivisa."),
        ("Alberi del Jardim da Estrela", "Cammino mattutino tra laghetti e alberature del Jardim da Estrela con osservazione di foglie e uccelli. L'itinerario facile prevede soste fotografiche e non richiede attrezzatura specialistica."),
        ("Sentieri di Monsanto", "Escursione simulata nel parco forestale di Monsanto tra pini e punti di vista sulla città. Si affrontano dislivelli moderati e si ragiona su biodiversità e protezione dal caldo."),
        ("Pausa nel giardino di Estrela", "Un'ora lenta tra sedute e ombra del Jardim da Estrela per leggere e ascoltare i suoni del quartiere. Il percorso resta breve e può essere svolto senza salite impegnative."),
        ("Acquerelli sul Tago", "Seduta di disegno lungo un tratto pubblico del lungofiume di Belém. Si osservano la luce sul Tago e le sagome delle imbarcazioni, con materiali semplici e pause frequenti."),
        ("Bici verso Belém", "Uscita ciclistica simulata sui percorsi consentiti del lungofiume verso Belém. Ritmo moderato con soste per osservare infrastrutture portuali e spazi riconvertiti della città."),
        ("Mobilità a Campo Grande", "Sessione mattutina di allungamento leggero e respirazione in un angolo tranquillo di Campo Grande. Movimenti adattabili ai principianti e pause in piedi evitano sforzi intensi."),
        ("Storie e corde di Lisbona", "Serata musicale simulata in una sala fittizia con racconti sul fado e sui quartieri del porto. Brani originali per voce e corde illustrano atmosfere e forme senza rappresentare concerti reali."),
        ("Esploratori della Baixa", "Gioco per famiglie tra le strade ortogonali della Baixa cercando segni della ricostruzione pombalina. Mappa e indizi invitano a osservare facciate e pavimentazioni senza attraversamenti frettolosi."),
        ("Orientamento sulle colline", "Esperienza simulata con mappa sui percorsi pubblici di Graça. Il gruppo impara a leggere curve di livello e punti di riferimento affrontando salite brevi e soste regolari."),
        ("Scalinate e miradouros", "Cammino simulato tra le scalinate pubbliche che collegano Mouraria e Graça. Si alternano gradini e belvedere con lettura della topografia, evitando vicoli privati e tratti non accessibili."),
    )),
    Destination("PT", "Porto", "OPO", "Porto Francisco Sá Carneiro", "Europe/Lisbon", (160, 165, 175, 170, 185), "Cedofeita", "Douro", (
        ("Ribeira e città mercantile", "Passeggiata tra le vie pubbliche della Ribeira osservando case strette e tracce dei commerci sul Douro. Il racconto collega ponti, magazzini e vita del fiume con pause sulle pendenze."),
        ("Azulejos e storie ferroviarie", "Percorso didattico simulato nell'area di São Bento sul racconto storico attraverso la ceramica. Riproduzioni permettono di analizzare scene, cornici e passaggi dal disegno alla superficie smaltata."),
        ("Incisioni di ponti e facciate", "Laboratorio in uno spazio fittizio di Cedofeita per stampare una piccola veduta del Douro. Sagome e timbri semplici traducono archi dei ponti e facciate in una composizione su carta."),
        ("Banchi del Bolhão", "Esplorazione gastronomica del contesto del Bolhão con assaggi di pane, formaggi e conserve vegetali. Si osservano mestieri del mercato e provenienza dei prodotti del nord del Portogallo."),
        ("Cucina conviviale del nord", "Laboratorio serale ispirato alle zuppe e ai petiscos del nord portoghese. Legumi, cavoli ed erbe diventano piccole preparazioni condivise con spiegazioni sulle varianti domestiche."),
        ("Giardini affacciati sul Douro", "Passeggiata mattutina nei giardini pubblici del Palácio de Cristal tra alberi e scorci sul fiume. Si osservano uccelli urbani e il rapporto tra pendii verdi e tessuto cittadino."),
        ("Paesaggio costiero di Foz", "Escursione simulata sui percorsi pubblici di Foz do Douro tra costa rocciosa e foce del fiume. Si riconoscono ambienti di estuario senza avvicinarsi alle onde o ai moli esposti."),
        ("Lettura a São Lázaro", "Pausa tranquilla nel giardino di São Lázaro con tempo per lettura e osservazione delle alberature. L'incontro resta in uno spazio compatto con sedute e cammino minimo."),
        ("Schizzi delle rive del Douro", "Sessione lenta di disegno da un affaccio pubblico sulla Ribeira. Si osservano linee dei tetti e riflessi delle barche usando matite e piccoli taccuini, senza esperienza richiesta."),
        ("Pedalata verso l'Atlantico", "Giro ciclistico simulato sui tratti consentiti tra il fronte fluviale e Foz. Soste frequenti illustrano il passaggio dal paesaggio urbano all'estuario, con attenzione al vento."),
        ("Risveglio nel verde di Boavista", "Sessione dolce di mobilità in uno spazio verde pubblico nell'area di Boavista. Esercizi semplici per schiena e spalle si alternano alla respirazione e a pause da seduti."),
        ("Racconti sonori del Douro", "Piccolo spettacolo simulato in una sala fittizia dedicato alle voci del fiume e ai mestieri portuali. Musica acustica originale accompagna racconti brevi con pubblico seduto."),
        ("Indizi sulle facciate di Cedofeita", "Gioco per famiglie cercando motivi ceramici, numeri e dettagli delle insegne nelle vie pubbliche di Cedofeita. Una mappa illustrata collega gli indizi senza entrare in botteghe private."),
        ("Mappa e dislivelli di Gaia", "Esperienza simulata di orientamento sui percorsi pubblici di Vila Nova de Gaia affacciati sul Douro. Si leggono quote e ponti con salite moderate e punti di controllo condivisi."),
        ("Scale tra città alta e Ribeira", "Cammino simulato tra scalinate pubbliche che collegano i quartieri alti alle rive del Douro. Pause regolari aiutano a osservare il paesaggio e a gestire gradini e pavimentazioni irregolari."),
    )),
    Destination("GR", "Atene", "ATH", "Atene Eleftherios Venizelos", "Europe/Athens", (145, 150, 120, 130, 100), "Koukaki", "Ulivo", (
        ("Atene tra Plaka e Anafiotika", "Passeggiata nei vicoli pubblici di Plaka e ai margini di Anafiotika osservando case, cortili e tracce della città ottomana. Il racconto collega vita quotidiana e paesaggio archeologico senza ingressi ai siti."),
        ("Figure e miti della scultura attica", "Incontro didattico simulato nell'area del Museo dell'Acropoli dedicato a scultura e miti. Riproduzioni spiegano pose, attributi delle divinità e tracce del colore nelle opere antiche."),
        ("Motivi greci su argilla fredda", "Laboratorio in uno spazio fittizio di Koukaki per modellare piccoli oggetti con argilla autoindurente. Motivi geometrici e foglie d'ulivo introducono tecniche decorative senza uso del forno."),
        ("Sapori attorno a Varvakios", "Percorso gastronomico nel contesto del mercato centrale con olive, pane e assaggi di legumi. Si confrontano erbe secche, stagionalità e abitudini della tavola ateniese con attenzione agli allergeni."),
        ("Mezze da condividere", "Laboratorio serale di piccoli mezze vegetali ispirati alle cucine greche. Il gruppo prepara creme di legumi e insalate, discutendo erbe, olio d'oliva e presentazione conviviale."),
        ("Mattino nel Giardino Nazionale", "Cammino tranquillo nei viali del Giardino Nazionale osservando palme, alberi e uccelli urbani. Schede semplici aiutano a riconoscere adattamenti al clima mediterraneo e zone d'ombra."),
        ("Sentieri bassi dell'Imetto", "Escursione simulata sui percorsi accessibili alle pendici dell'Imetto tra pini ed erbe aromatiche. Si evitano tratti esposti e si prevedono soste frequenti, con trasferimenti indicativi inclusi."),
        ("Pausa nel verde di Atene", "Ora lenta in un'area tranquilla del Giardino Nazionale per leggere e riposare all'ombra. Il cammino è breve e non comprende visite a edifici governativi o siti archeologici."),
        ("Disegnare i tetti di Koukaki", "Seduta di schizzo urbano da un punto pubblico di Koukaki per osservare balconi e profili delle colline. Materiali semplici e sgabelli accompagnano esercizi di linea e composizione."),
        ("Bici sul fronte di Faliro", "Percorso ciclistico simulato sui tratti consentiti del fronte costiero di Faliro. Il programma prevede trasferimento indicativo, casco e soste per leggere la trasformazione del paesaggio urbano."),
        ("Mobilità ai piedi di Filopappo", "Sessione mattutina di respirazione e allungamento leggero in un'area pianeggiante ai piedi della collina. Movimenti in piedi e pause evitano salite o esercizi ad alta intensità."),
        ("Miti raccontati in musica", "Spettacolo simulato in una sala fittizia con racconti mitologici e accompagnamento acustico originale. Le storie introducono personaggi e simboli senza richiedere conoscenze di greco antico."),
        ("Piccoli archeologi di quartiere", "Gioco per famiglie nei percorsi pubblici di Plaka cercando colonne riutilizzate, motivi decorativi e iscrizioni visibili. Indizi illustrati spiegano come leggere le tracce del passato senza scavare o toccare reperti."),
        ("Orientamento sulla collina di Filopappo", "Esperienza simulata con mappa lungo i sentieri consentiti di Filopappo. Piccoli gruppi individuano punti di riferimento dell'Acropoli e della costa affrontando terreno irregolare e brevi salite."),
        ("Gradini e panorama del Licabetto", "Cammino simulato su un tratto dei percorsi pubblici del Licabetto con soste panoramiche. Si affrontano gradini e pendenze moderate, adattando la salita al gruppo e alle condizioni del caldo."),
    )),
    Destination("GR", "Salonicco", "SKG", "Salonicco Macedonia", "Europe/Athens", (125, 130, 105, 115, 95), "Ladadika", "Thermaikos", (
        ("Salonicco tra imperi e quartieri", "Passeggiata tra l'area della Rotonda e le vie del centro osservando tracce romane, bizantine e ottomane. Il racconto si basa su facciate e spazi pubblici senza accessi ai monumenti."),
        ("Mosaici e simboli bizantini", "Attività didattica simulata sul patrimonio bizantino nell'area dei musei cittadini. Riproduzioni mostrano tessere, fondi dorati e simboli, collegandoli alla storia della città portuale."),
        ("Tessere di carta macedoni", "Laboratorio in uno spazio fittizio di Ladadika per creare un piccolo mosaico di carta ispirato a motivi bizantini. Si sperimentano ritmi geometrici e accostamenti cromatici senza materiali taglienti."),
        ("Assaggi al mercato di Kapani", "Percorso gastronomico nel contesto di Kapani tra olive, spezie e prodotti da forno. Gli assaggi raccontano gli scambi balcanici e mediterranei e segnalano la presenza di glutine e sesamo."),
        ("Mezze del golfo Termaico", "Laboratorio serale ispirato alle tavole conviviali di Salonicco con verdure, legumi ed erbe. Si preparano piccoli piatti da condividere discutendo influenze della Macedonia e del mare."),
        ("Mattino sulla Nea Paralia", "Cammino sul lungomare della Nea Paralia osservando gabbiani, giardini tematici e profilo del golfo. Il percorso è pianeggiante con pause fotografiche e lettura del paesaggio marino."),
        ("Verde periurbano di Seich Sou", "Escursione simulata sui sentieri consentiti della foresta di Seich Sou tra pini e viste sulla città. Si mantengono dislivelli moderati e si verifica l'accessibilità in base alle condizioni ambientali."),
        ("Pausa nei giardini del lungomare", "Ora lenta in uno dei giardini pubblici della Nea Paralia per leggere e osservare il golfo. Sedute e cammino breve rendono l'attività adatta anche a chi cerca una pausa tra visite."),
        ("Acquerelli del golfo Termaico", "Sessione tranquilla di disegno da un punto pubblico sul lungomare, dedicata alla linea dell'orizzonte e alle barche. Matite e colori ad acqua sono previsti con esercizi per principianti."),
        ("Bici sulla Nea Paralia", "Giro ciclistico simulato lungo i tratti consentiti del lungomare di Salonicco. Ritmo moderato e soste nei giardini permettono di osservare la relazione tra porto, città e spazi verdi."),
        ("Risveglio vicino alla Torre Bianca", "Sessione dolce in un'area tranquilla del verde costiero vicino alla Torre Bianca. Si lavora su mobilità e respirazione senza entrare nel monumento e senza esercizi intensi."),
        ("Storie musicali di Ladadika", "Spettacolo acustico simulato in una piccola sala fittizia di Ladadika con racconti di mercanti e viaggiatori. Brani originali introducono incontri culturali tra Balcani e Mediterraneo."),
        ("Detective delle insegne del porto", "Gioco per famiglie tra le vie pubbliche di Ladadika cercando insegne storiche e dettagli dei magazzini. Una mappa illustrata collega gli indizi evitando le aree portuali operative."),
        ("Bussola tra le mura alte", "Esperienza simulata di orientamento sui percorsi pubblici di Ano Poli. Si usano mappa e riferimenti delle mura per trovare punti di controllo tra strade in pendenza e piccoli slarghi."),
        ("Scalinate di Ano Poli", "Cammino simulato tra le scalinate della città alta con pause sugli affacci del golfo. Il percorso richiede buona mobilità e segue solo passaggi pubblici, rispettando la quiete delle case."),
    )),
)
