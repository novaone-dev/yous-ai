"""Visualisation Pygame de l'environnement physique Yous AI."""

import sys
import pygame

from environnement import (
    Environnement,
    tirer_loi_aleatoire,
)

pygame.init()

LARGEUR = 800
HAUTEUR = 600
FPS = 60

screen = pygame.display.set_mode(
    (LARGEUR, HAUTEUR)
)

pygame.display.set_caption(
    "Yous AI 1.6 — Visualiseur physique"
)

clock = pygame.time.Clock()

font = pygame.font.SysFont(
    "Arial",
    18,
)

env = Environnement()


def nouvelle_loi():
    """Tire une loi aléatoire et crée un nouvel environnement."""

    loi = tirer_loi_aleatoire()

    print(
        f"Nouvelle loi : "
        f"g={loi['gravite']:.1f}, "
        f"masse={loi['masse']:.2f}, "
        f"restitution={loi['restitution']:.2f}, "
        f"frottement={loi['frottement']:.2f}"
    )

    return Environnement(**loi)


def afficher_texte(texte, x, y, couleur=(230, 230, 230)):
    image = font.render(
        texte,
        True,
        couleur,
    )
    screen.blit(image, (x, y))


def dessiner():
    screen.fill((20, 20, 30))

    # Sol.
    pygame.draw.rect(
        screen,
        (80, 80, 100),
        (
            0,
            int(env.sol),
            LARGEUR,
            HAUTEUR - int(env.sol),
        ),
    )

    objet = env.objet

    # Objet physique.
    pygame.draw.circle(
        screen,
        (255, 200, 60),
        (
            int(objet["x"]),
            int(objet["y"]),
        ),
        int(objet["r"]),
    )

    # Informations physiques.
    afficher_texte(
        f"Position : x={objet['x']:.1f}  y={objet['y']:.1f}",
        15,
        15,
    )

    afficher_texte(
        f"Vitesse : vx={objet['vx']:.1f}  vy={objet['vy']:.1f}",
        15,
        40,
    )

    afficher_texte(
        f"Masse : {env.masse:.2f}",
        15,
        65,
    )

    afficher_texte(
        f"Gravite : {env.gravite:.2f}",
        15,
        90,
    )

    afficher_texte(
        "Fleches gauche/droite : impulsion horizontale",
        15,
        125,
    )

    afficher_texte(
        "Fleche haut : saut | R : nouvelle loi | ESC : quitter",
        15,
        150,
    )

    pygame.display.flip()


def main():
    global env

    running = True

    while running:
        clock.tick(FPS)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False

                elif event.key == pygame.K_LEFT:
                    env.action("gauche")

                elif event.key == pygame.K_RIGHT:
                    env.action("droite")

                elif event.key == pygame.K_UP:
                    env.action("saut")

                elif event.key == pygame.K_r:
                    env = nouvelle_loi()

        # Le moteur utilise son DT interne.
        env.pas()

        dessiner()

    pygame.quit()
    sys.exit(0)

    
if __name__ == "__main__":
    main()