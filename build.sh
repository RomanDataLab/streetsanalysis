#!/bin/bash
# Replace placeholder with actual Mapbox token from environment variable
sed -i "s/__MAPBOX_TOKEN__/${MAPBOX_TOKEN}/g" public/mapbox-config.js
