// Piastra base per Raspberry Pi 5. Tutte le quote sono in mm.

/* [Piastra] */
// Mantieni le stesse quote di ingombro nella piastra superiore.
lunghezza_x = 156;
larghezza_y = 126;
spessore = 2;

/* [Distanziali M2.5] */
// Usa gli stessi valori della piastra superiore.
diametro_distanziali = 2.8;
// Rientro del centro da entrambi i bordi dell'angolo.
rientro_distanziali = 7;

/* [Hidden] */
centro = [60, 50];
angolo = centro - [lunghezza_x, larghezza_y] / 2;

// Fissaggi copiati dalla piastra originale, già provati sul Raspberry Pi 5.
diametro_viti_pcb = 3.2;
fori_pcb = [[30, 25], [90, 25], [30, 75], [90, 75]];

fori_distanziali = [
    for (x = [rientro_distanziali, lunghezza_x - rientro_distanziali],
         y = [rientro_distanziali, larghezza_y - rientro_distanziali])
        angolo + [x, y]
];

module foro_passante(posizione, diametro, facce = 0) {
    translate([posizione.x, posizione.y, -0.1])
        cylinder(d = diametro, h = spessore + 0.2, $fn = facce, $fa = 12, $fs = 2);
}

difference() {
    translate([angolo.x, angolo.y, 0])
        cube([lunghezza_x, larghezza_y, spessore]);

    for (foro = fori_pcb) foro_passante(foro, diametro_viti_pcb);
    for (foro = fori_distanziali) foro_passante(foro, diametro_distanziali, 64);
}
