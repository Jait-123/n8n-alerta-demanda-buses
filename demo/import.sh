#!/bin/sh
# Importa credenciales de demo y flujos la primera vez. No pisa cambios hechos en el editor.
set -e
marker=/home/node/.n8n/.demo-imported
[ -f "$marker" ] && exit 0
n8n import:credentials --input=/demo/credentials.demo.json
n8n import:workflow --separate --input=/workflows
for id in busesErrores0001 busesDecision001 busesEvaluar0001 busesPlanificar1; do n8n publish:workflow --id="$id"; done
touch "$marker"
