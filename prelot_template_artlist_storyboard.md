# PRELØT — Template Prompt Architect : Artlist Video Storyboard

Basé sur la section 23 (Prompt Architect) et 24 (Visual Continuity) de PRELOT_PROJECT_VISION.md
Contrainte obligatoire : MAX_PROMPT_LENGTH = 2000 caractères par shot (section 15)

## 1. Logique générale

Un storyboard PRELØT = une liste de shots qui partagent une même Continuity DNA (personnage, environnement, caméra, lumière) pour garder une cohérence visuelle d'un clip à l'autre, mais dont le bloc `ACTION` change à chaque shot.

```text
StoryboardRequest
 ├─ song_context        (référence au Composer)
 ├─ continuity           (Character DNA + Environment + Cinematography — commun à tous les shots)
 └─ shots[]
     ├─ shot_id
     ├─ blocks (SUBJECT, ENVIRONMENT, ACTION, CAMERA, LIGHTING, STYLE, FX, PHYSICS, NEGATIVE)
     ├─ duration
     └─ compiled_prompt  (résultat final ≤ 2000 caractères)
```

## 2. JSON — StoryboardRequest (objet normalisé, provider-agnostic)

```json
{
  "song_context": {
    "project": "Tiohtia",
    "artist": "PRELØT",
    "mood": "nocturne, feu de camp, forêt, émotion sans mélancolie",
    "bpm": 120,
    "genre": "Organic / Afro / Deep House"
  },

  "continuity": {
    "character": {
      "gender": "female",
      "wardrobe": "flowing dark linen dress, minimal jewelry",
      "hair": "long dark hair, loose",
      "notes": "no face close-up unless specified per shot"
    },
    "environment": {
      "location": "forest clearing",
      "fire": true,
      "night": true,
      "weather": "clear, light mist near ground"
    },
    "cinematography": {
      "lens": "35mm",
      "movement_default": "slow handheld orbit",
      "lighting": "warm firelight, cool moonlight fill",
      "lut": "warm amber shadows, desaturated blues"
    }
  },

  "shots": [
    {
      "shot_id": "01_establishing",
      "duration": 8,
      "aspect_ratio": "9:16",
      "resolution": "1080p",
      "provider": "artlist",
      "mode": "text_to_video"
    }
  ]
}
```

## 3. Bloc Prompt Architect — gabarit par shot

Copier ce gabarit pour chaque shot. Chaque ligne remplie doit rester courte — l'objectif est un prompt final compilé ≤ 2000 caractères.

```text
SUBJECT:      [qui / quoi est au centre du plan]
ENVIRONMENT:  [lieu, décor, ambiance physique]
ACTION:       [ce qui se passe dans CE shot précisément]
COMPOSITION:  [cadrage, angle caméra, rapport d'aspect]
CAMERA:       [mouvement, focale]
LIGHTING:     [source, couleur, intensité]
STYLE:        [référence visuelle, grain, rendu]
FX:           [particules, fumée, reflets, etc. — optionnel]
PHYSICS:      [comportement du tissu, feu, eau, cheveux — optionnel]
CONTINUITY:   [éléments hérités de la Continuity DNA à respecter]
NEGATIVE:     [ce qu'il faut éviter dans ce plan]
OUTPUT:       [durée, ratio, résolution]
```

## 4. Règle de compilation vers le prompt final

Ordre de compilation recommandé pour un prompt texte unique (format Artlist) :

```text
[SUBJECT], [ACTION], in [ENVIRONMENT]. 
Camera: [CAMERA]. Lighting: [LIGHTING]. Style: [STYLE].
[FX si présent]. [PHYSICS si présent].
Negative: [NEGATIVE].
```

Règle de troncature si > 2000 caractères, dans cet ordre de priorité (du moins prioritaire au plus prioritaire à couper) :

1. `STYLE` (raccourcir en premier)
2. `FX` / `PHYSICS` (optionnels, coupables entièrement)
3. `NEGATIVE` (garder 2-3 termes clés max)
4. Ne jamais couper `SUBJECT`, `ACTION`, `CAMERA`

## 5. Exemple rempli — shot de référence Tiohtià

```text
SUBJECT:      A woman with long dark hair, flowing dark linen dress
ENVIRONMENT:  Forest clearing at night, campfire, light ground mist
ACTION:       She slowly walks toward the fire, gaze lifted upward
COMPOSITION:  9:16 vertical, medium-full shot, low eye-level angle
CAMERA:       Slow handheld orbit, 35mm lens
LIGHTING:     Warm firelight on skin, cool moonlight rim light
STYLE:        Organic, cinematic, filmic grain, warm amber shadows
FX:           Sparks drifting upward from the fire
PHYSICS:      Fabric moving naturally with slow walk, hair drifting slightly
CONTINUITY:   Same character wardrobe and environment as shot 01
NEGATIVE:     no neon colors, no oversaturation, no face close-up, no text overlay
OUTPUT:       8s, 9:16, 1080p
```

Prompt compilé (Artlist, ≤ 2000 car.) :

```text
A woman with long dark hair, flowing dark linen dress, slowly walking toward 
a campfire in a forest clearing at night, gaze lifted upward, light ground 
mist. Camera: slow handheld orbit, 35mm lens. Lighting: warm firelight on skin, 
cool moonlight rim light. Style: organic, cinematic, filmic grain, warm amber 
shadows. FX: sparks drifting upward from the fire. Physics: fabric moving 
naturally, hair drifting slightly. Negative: no neon colors, no oversaturation, 
no face close-up, no text overlay.
```

(≈ 560 caractères — large marge sous la limite de 2000, ce qui laisse de la place pour enrichir le style ou ajouter des détails de continuité sur des shots plus complexes.)

## 6. Notes d'implémentation pour `PromptArchitect`

* La `continuity` (section 2) doit être injectée automatiquement dans chaque shot avant compilation, pour éviter que l'utilisateur ait à la retaper.
* Une fonction `compile_prompt(shot, continuity) -> str` doit :
   1. fusionner les blocs continuity + shot ;
   2. générer le texte compilé en prose ;
   3. vérifier `len(prompt) <= 2000` ;
   4. appliquer la règle de troncature (section 4) si dépassement ;
   5. retourner le prompt final + un flag `truncated: bool`.
* Le `Provider Adapter` (`artlist.py`) reçoit ce prompt déjà validé — il ne doit jamais avoir à connaître la logique de troncature lui-même (garder ça dans `PromptArchitect`, provider-agnostic).
* Ce même gabarit peut être réutilisé tel quel pour Kling / Luma / Runway en ajustant seulement l'ordre/format de compilation dans l'adapter correspondant, sans toucher aux blocs eux-mêmes.
