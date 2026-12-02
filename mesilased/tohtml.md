Mesilaste koloonia dünaamika uurimise laborikirjed

Mesilased elavad massilistes kolooniates. Tüüpiliselt kümnetes tuhandetes isendeid teevad tööd, et täita kollektiivne eesmärk. Nende kooselu-melu saab monitoorida kasutades helisensoreid. Siin on väike analüüs, mis ma tegin Kaggle’i mesitaru helisalvestistest https://www.kaggle.com/datasets/harshkumar1711/beehive-audio-dataset-with-queen-and-without-queen/data Andmestikus oli 2000 kuningannata koloonia helisalvestist, 4000 kuningannaga helisalvestist ja 2000 müra salvestust. Heliklipid olid 10 sekundit pikad, salvestamissagedusega 32,000 Hz.

Ma tegin kõige pealt spektrogrammi ühest helifailist kasutades lühiajalist Fourier teisendust (short-time Fourier transform, STFT). See on näidatud joonisel 1 ja 2. Spektrogramm tundus mürane ja seal ei olnud väga palju tunnuseid. Näha oli nõrku vertikaalseid jooni, mis võivad olla lihtsalt shot müra (shot noise) või mingid väga lühiajalised broad-band sündmused. Samuti oli näha horisontaalseid triipe, mis näitavad, et teatud sagedused esinevad pidevalt salvestise ajal. 

Helisignaal on ühedimensionaalne, aga ma tahaks seda uurida mitme-dimensionaalsete meetoditega, sest need on väga võimsad (PCA etc). Tekkis mõte kasutada vana aga väga võimsat ja ilusat meetodit– Takensi ajaviitega sisestamist (Takens delay embedding). See on matemaatiline meetod (põhineb Floris Takensi 1981. aasta teoreemil), millega saab ühe mõõdetud aegrea põhjal taastada terve mitmemõõtmelise dünaamilise süsteemi olekuruumi ja atraktori struktuuri. 

Siin on meetodi kood, see on väga lühike ja lihtne.

class TakensEmbedding:

    def __init__(self, dimension=3, delay=20, stride=1):

        self.dimension = dimension
        self.delay = delay
        self.stride = stride

    def transform(self, x):

        window_size = (
            (self.dimension - 1) * self.delay + 1
        )

        if len(x) < window_size:
            raise ValueError("Signal is too short.")

        windows = sliding_window_view(
            x, window_size
        )

        return windows[::self.stride, ::self.delay]

3D Takensi ruumi plottimisel selgus, et sisestus on Gaussi kujuga (joonis 3). Ma genereerisin Gaussi mesilaste simulatsiooni, fittitud parameetritega ja see nägi välja täpselt nagu meie data. QQ-plot (joonis 4) näitas, et jaotus on üldiselt sarnane Gaussile aga sellel on paksud sabad. Sabad on ilmselt tingitud nendest lokaliseeritud broadband eventidest, millest ma rääkisin alguses (neid oli näha spektrogrammil).

Ma suurendasin ruumi dimensiooni ja kasutasin neid parameetreid, et genereerida 30 dimensionaalse Takensi viite ruumi.

Me kasutasime neid parameetreid:

DIMENSION = 30 #See on 3D sisestus!
DELAY_MS = 1
SAMPLE_RATE = 16000
STRIDE = 5

tau = round(SAMPLE_RATE * DELAY_MS / 1000)

(andmed resamplesin 16,000 Hz peale laadimisel). 

Siis ma hindasin statistiliselt 30x30 kovariatsiioni maatriksid kõikidel heliklippidel, eesmärgiga teada saada kas kuninganna ja kuningannata ajaseeriatel on erinev kovariatsiooni geomeetria. Siis ma tegin kovariatsiooni maatriksid 900 dimensiooniga vektoriks (flattening) ja sain 8000x900 dimensionaalse maatriksi. 

Seejärel jooksutasin Peakomponentide Analüüsi (PCA), mis leiab kõige suurema variatsiioniga dimensioonid kõrgdimensionaalses ruumis. Tulemuseks on joonis 5, kus on näha et erinevate klassidega heliklipid on erinevates asukohtades peakomponentide ruumis ja klasterduvad. See tähendab, et ajaline dünaamika, mida Takensi sisestused kinni püüavad on erinev kuninganna ja kuningannata helisalvestistes. 

Nüüd tuleb osa analüüsist, mis matemaatiliselt tuleneb sellest et Takensi sisestused ja ajaseeria kovariatsioon on tihedas ühenduses. Tuleb välja, et keskmistatud autokorrelatsiooni (üle erinevate klasside– müra, kuninganna, kuningannata) erinevate heli klippide ajaseeriates on võimalik arvutada Takensi sisestuste kovariatsioonimaatriksitest. Tulemus on joonisel 6. 

Need joonised viitavad sellele, et kuningannaga ja kuningannata kolooniate ajaseeriatel on erinev dünaamika, mis ei ole palja silmaga nähtav spektrogrammidest või punktipilvedest näha. Ajadünaamika mitmemõõtmelises viiteruumis on erineva kovariatsiooni struktuuriga ehk sisestatud andmepunktidel on erinev orientatsioon ja ulatus Takensi viiteruumis. Põnev tulemus!

Kuid üks küsimus, mis jäi kripeldama on joonisel 7. Andmetes on mustreid, mis ei ole kirjeldatavad Gaussi mudeliga ja kovariatsioonidega, mis me leidsime. Need broadband sündmused, mis spektrogrammis esinevad ja mida on näha QQ-plotilt on detekteeritavad ja eraldatavad ja Gaussi mudel annab neile väikse tõenäosuse. Nende uurimise jätan järgmiseks korraks. 



