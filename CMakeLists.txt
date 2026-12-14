cmake_minimum_required(VERSION 3.16)

# Permite definir un target propio llamado "test" (el requisito del proyecto es
# `cmake --build build --target test`). Sin esto, el generador Makefiles reserva
# ese nombre para CTest.
if(POLICY CMP0037)
    cmake_policy(SET CMP0037 OLD)
endif()

project(WildGraft C)

option(DEBUG "Compilación de depuración (log a ms0:.../log.txt)" OFF)

set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)
add_compile_options(-Wall -Wextra -G0)

# --- Ejecutable del juego ---
add_executable(WildGraft
    src/main.c
    src/core/dataset.c
    src/core/typechart.c
    src/core/combat.c
    src/core/mesh.c
    src/core/creature.c
    src/core/montaje.c
    src/core/saves.c
    src/core/rng.c
    src/core/battle.c
    src/core/level_map.c
    src/core/progress.c
    src/core/town.c
    src/core/adpcm.c
    src/core/sfx.c
    src/psp/gfx.c
    src/psp/input.c
    src/psp/audio.c
    src/psp/io.c
    src/psp/log.c
    src/psp/watchdog.c
    src/psp/text.c
    src/psp/sprite.c
    src/psp/ui.c
    src/scene/app.c
    src/scene/title_scene.c
    src/scene/lab_scene.c
    src/scene/battle_scene.c
    src/scene/result_scene.c
    src/scene/combat_scene.c
    src/scene/hero_select_scene.c
    src/scene/level_scene.c
    src/scene/walker.c
    src/scene/explore_ui.c
    src/scene/name_input.c
    src/scene/town_scene.c
    src/scene/first_fusion_scene.c
)

target_include_directories(WildGraft PRIVATE src)

if(DEBUG)
    target_compile_definitions(WildGraft PRIVATE DEBUG)
endif()

# Carpeta de datos del juego; la build de PSPLink usa "host0:" (tools/psplink.sh).
set(WG_BASE_DIR "" CACHE STRING "Carpeta del juego en la PSP (vacío = ms0:/PSP/GAME/wildgraft)")
if(WG_BASE_DIR)
    target_compile_definitions(WildGraft PRIVATE WG_BASE="${WG_BASE_DIR}")
endif()

target_link_libraries(WildGraft PRIVATE
    pspgum pspgu pspge pspdisplay pspctrl pspaudio psppower psprtc pspdebug m
)

if(PSP)
    # pack-pbp va en POST_BUILD: sin esto, cambiar el icono no rehace el EBOOT.
    set_property(TARGET WildGraft APPEND PROPERTY LINK_DEPENDS ${CMAKE_SOURCE_DIR}/assets/ICON0.PNG)
    create_pbp_file(
        TARGET WildGraft
        TITLE "WildGraft"
        ICON_PATH ${CMAKE_SOURCE_DIR}/assets/ICON0.PNG
        BACKGROUND_PATH NULL
        PREVIEW_PATH NULL
        VERSION 01.00
    )
endif()

# --- Target: convertir CSV -> assets/*.bin y generar modelos placeholder ---
add_custom_target(data
    COMMAND python3 ${CMAKE_SOURCE_DIR}/tools/convert_data.py
    COMMAND python3 ${CMAKE_SOURCE_DIR}/tools/build_model.py
    COMMAND python3 ${CMAKE_SOURCE_DIR}/tools/build_font.py
    COMMAND python3 ${CMAKE_SOURCE_DIR}/tools/build_level.py
    WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
    COMMENT "Generando assets desde data/*.csv"
)

# --- Target: regenerar la música y los efectos (necesita numpy y scipy; fuera de `data` por eso) ---
add_custom_target(music
    COMMAND python3 ${CMAKE_SOURCE_DIR}/tools/build_music.py
    WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
    COMMENT "Sintetizando assets/music y assets/sfx"
)

# --- Target: compilar+desplegar+lanzar en PPSSPP (usa tools/run.sh) ---
# Depende del EBOOT para que esté recién compilado; run.sh despliega y lanza.
# EMU elige el emulador: "windows" (por defecto) o "linux" (PPSSPPSDL/Flatpak vía WSLg).
set(EMU "windows" CACHE STRING "Emulador para el target 'run': windows | linux")
if(EMU STREQUAL "linux")
    set(WG_RUN_ARGS --launch-only --linux)
else()
    set(WG_RUN_ARGS --launch-only)
endif()
add_custom_target(run
    COMMAND bash ${CMAKE_SOURCE_DIR}/tools/run.sh ${WG_RUN_ARGS}
    DEPENDS WildGraft data
    WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
    USES_TERMINAL
    COMMENT "Lanzando WildGraft en PPSSPP"
)

# --- Target: tests de lógica con gcc NATIVO del PC (no PSPSDK) ---
add_custom_target(test
    COMMAND bash ${CMAKE_SOURCE_DIR}/tools/test.sh
    WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
    USES_TERMINAL
    COMMENT "Compilando y ejecutando los tests nativos"
)
