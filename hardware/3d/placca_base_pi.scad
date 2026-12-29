// Piastra base per Raspberry Pi 5. Tutte le quote sono in mm.

/* [Piastra] */
// Mantieni le stesse quote di ingombro nella piastra superiore.
lunghezza_x = 156;
larghezza_y = 126;
spessore = 2;

/* [Fissaggi Raspberry Pi 5] */
diametro_viti_pcb = 3.2;

/* [Distanziali M2.5] */
diametro_distanziali = 3.0;
// Rientro del centro da entrambi i bordi, come sulle piastre superiori.
rientro_distanziali = 7;

/* [Hidden] */
centro = [60, 50];
angolo = centro - [lunghezza_x, larghezza_y] / 2;

// Interassi del disegno meccanico Raspberry Pi 5 RP-008347-DS-1.
interasse_pcb = [58, 49];
fori_pcb = [
    for (dx = [-1, 1], dy = [-1, 1])
        centro + [dx * interasse_pcb.x, dy * interasse_pcb.y] / 2
];

fori_distanziali = [
    for (x = [rientro_distanziali, lunghezza_x - rientro_distanziali],
         y = [rientro_distanziali, larghezza_y - rientro_distanziali])
        angolo + [x, y]
];

module foro_passante(posizione, diametro) {
    translate([posizione.x, posizione.y, -0.1])
        cylinder(d = diametro, h = spessore + 0.2, $fn = 64);
}

difference() {
    translate([angolo.x, angolo.y, 0])
        cube([lunghezza_x, larghezza_y, spessore]);

    for (foro = fori_pcb) foro_passante(foro, diametro_viti_pcb);
    for (foro = fori_distanziali) foro_passante(foro, diametro_distanziali);
}
