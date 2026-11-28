// Piastra antenne 5G ricostruita dal G-code OrcaSlicer. Quote in mm.

/* [Piastra] */
// Stesso ingombro della base Raspberry Pi.
lunghezza_x = 156;
larghezza_y = 126;
spessore = 2;

/* [Antenne 5G] */
diametro_antenne = 6.5;
// Rientri del centro dei fori dai bordi della piastra.
rientro_antenne_x = 14;
rientro_antenne_y = 16;

/* [Distanziali M2.5] */
// Stesse quote della base Raspberry Pi.
diametro_distanziali = 2.8;
rientro_distanziali = 7;

/* [Hidden] */
centro = [60, 50];
angolo = centro - [lunghezza_x, larghezza_y] / 2;

// Quote nominali ricavate dai perimetri estrusi e dalla compensazione fori.
diametro_apertura_ventola = 38;
diametro_viti_ventola = 3;
interasse_viti_ventola = 32;
diametro_viti_supporto = 2.5;
fori_supporto = [[30, 25], [90, 25], [30, 75], [90, 75]];
fori_ventola = [
    for (dx = [-1, 1], dy = [-1, 1])
        centro + [dx, dy] * (interasse_viti_ventola / 2)
];

// Tre fori su un lato lungo, due sull'altro, sfalsati di mezzo passo.
passo_antenne = lunghezza_x / 2 - rientro_antenne_x;
scarto_y_antenne = larghezza_y / 2 - rientro_antenne_y;
fori_antenne = concat(
    [for (i = [-1, 0, 1]) centro + [i * passo_antenne, scarto_y_antenne]],
    [for (i = [-0.5, 0.5]) centro + [i * passo_antenne, -scarto_y_antenne]]
);

fori_distanziali = [
    for (x = [rientro_distanziali, lunghezza_x - rientro_distanziali],
         y = [rientro_distanziali, larghezza_y - rientro_distanziali])
        angolo + [x, y]
];

module foro_passante(posizione, diametro, facce = 0) {
    // Per facce = 0, le quote riproducono la discretizzazione rilevata nel G-code.
    translate([posizione.x, posizione.y, -0.1])
        cylinder(d = diametro, h = spessore + 0.2, $fn = facce, $fa = 12, $fs = 2);
}

difference() {
    translate([angolo.x, angolo.y, 0])
        cube([lunghezza_x, larghezza_y, spessore]);

    foro_passante(centro, diametro_apertura_ventola);
    for (foro = fori_ventola) foro_passante(foro, diametro_viti_ventola);
    for (foro = fori_supporto) foro_passante(foro, diametro_viti_supporto);
    for (foro = fori_antenne) foro_passante(foro, diametro_antenne);
    for (foro = fori_distanziali) foro_passante(foro, diametro_distanziali, 64);
}
