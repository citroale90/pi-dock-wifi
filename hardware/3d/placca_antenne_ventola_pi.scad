// Piastra superiore per Raspberry Pi 5. Tutte le quote sono in mm.

/* [Piastra] */
// Mantieni le stesse quote di ingombro nella piastra base.
lunghezza_x = 156;
larghezza_y = 126;
spessore = 2;

/* [Antenne RP-SMA] */
diametro_antenne = 6.6;
// Distanza in X dal bordo laterale al centro del foro più esterno.
rientro_antenne = 14;
// Sfalsamento in X tra fori consecutivi sullo stesso lato.
sfalsamento_x = 12;
passo_y = 28;
// Sfalsamento in Y tra le due file.
sfalsamento_y = 14;

/* [Distanziali M2.5] */
// Diametro passante e rientro del centro da entrambi i bordi dell'angolo.
diametro_distanziali = 2.8;
rientro_distanziali = 7;

/* [Hidden] */
// Riferimento XY e quota di appoggio della piastra originale.
centro = [60, 50];
z_inferiore = 10;
angolo = centro - [lunghezza_x, larghezza_y] / 2;

// Fori originali della ventola, indipendenti dalle dimensioni esterne.
diametro_apertura_ventola = 38;
diametro_viti_ventola = 3.3;
interasse_viti_ventola = 32;
fori_ventola = [
    for (dx = [-1, 1], dy = [-1, 1])
        centro + [dx, dy] * (interasse_viti_ventola / 2)
];

// Fissaggi della piastra originale, già provati sul Raspberry Pi 5.
diametro_viti_pcb = 3.2;
fori_pcb = [[30, 25], [90, 25], [30, 75], [90, 75]];

fori_distanziali = [
    for (x = [rientro_distanziali, lunghezza_x - rientro_distanziali],
         y = [rientro_distanziali, larghezza_y - rientro_distanziali])
        angolo + [x, y]
];

// Quattro fori a sinistra. La rotazione di 180° genera la fila destra.
prima_y = centro.y - (3 * passo_y + sfalsamento_y) / 2;
fori_antenne_sinistra = [
    for (i = [0:3])
        [angolo.x + rientro_antenne + (i % 2) * sfalsamento_x,
         prima_y + i * passo_y]
];
fori_antenne_destra = [for (foro = fori_antenne_sinistra) 2 * centro - foro];

module foro_passante(posizione, diametro, facce = 0) {
    // Con facce = 0, conserva la discretizzazione dei fori originali.
    translate([posizione.x, posizione.y, z_inferiore - 0.1])
        cylinder(d = diametro, h = spessore + 0.2, $fn = facce, $fa = 12, $fs = 2);
}

difference() {
    translate([angolo.x, angolo.y, z_inferiore])
        cube([lunghezza_x, larghezza_y, spessore]);

    foro_passante(centro, diametro_apertura_ventola);
    for (foro = fori_ventola) foro_passante(foro, diametro_viti_ventola);
    for (foro = fori_pcb) foro_passante(foro, diametro_viti_pcb);
    for (foro = concat(fori_antenne_sinistra, fori_antenne_destra))
        foro_passante(foro, diametro_antenne);
    for (foro = fori_distanziali) foro_passante(foro, diametro_distanziali, 64);
}
