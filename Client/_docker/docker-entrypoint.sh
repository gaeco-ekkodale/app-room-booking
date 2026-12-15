#!/bin/sh
# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

# Replace environment variables in all JavaScript files
# This allows runtime configuration of the built application

# Every key of ENV_SCHEMA in env.d.ts got a placeholder at build time. A key declared as null has
# no default and must be set in the environment; a key with a string value falls back to it.
SCHEMA=$(sed -n '/^export const ENV_SCHEMA = {/,/^}/p' /app/env.d.ts)
KEYS=$(printf '%s\n' "$SCHEMA" | grep -oE '^  VITE_[A-Z0-9_]+' | tr -d ' ')

# Prints the default declared for a key, or nothing when it is null
default_of() {
    printf '%s\n' "$SCHEMA" | sed -nE "s/^  $1: \"([^\"]*)\".*\$/\1/p"
}

echo "Validating required environment variables..."

MISSING_VARS=""
for name in $KEYS; do
    eval "value=\${$name}"
    if [ -z "$value" ] && [ -z "$(default_of "$name")" ]; then
        MISSING_VARS="$MISSING_VARS $name"
    fi
done

if [ -n "$MISSING_VARS" ]; then
    echo "ERROR: Required environment variables are not set:$MISSING_VARS"
    echo "Please set these variables in your docker-compose.yml or environment."
    exit 1
fi

echo "All required environment variables are set."
echo "Injecting runtime environment variables..."

for name in $KEYS; do
    placeholder="${name}_PLACEHOLDER"

    eval "value=\${$name}"
    if [ -z "$value" ]; then
        value=$(default_of "$name")
        echo "Using default value for ${name}"
    fi

    echo "Replacing ${placeholder} with value from ${name}"

    # Escape what is special in the replacement of the s|...|...| below: backslash, & and the | delimiter
    escaped_value=$(printf '%s' "$value" | sed 's/[\\&|]/\\&/g')

    # Find all JS files and replace the placeholder
    find /usr/share/nginx/html -type f -name "*.js" -exec sed -i \
      "s|${placeholder}|${escaped_value}|g" {} \;
done

echo "Environment variables injected successfully"

# Execute the CMD
exec "$@"
