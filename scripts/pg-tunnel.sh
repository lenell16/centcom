#!/bin/bash
set -euo pipefail

# =============================================================================
# pg-tunnel - PostgreSQL SSH Tunnel Manager
# =============================================================================
#
# A config-driven SSH tunnel manager for PostgreSQL databases.
# Uses SSH ControlMaster for robust tunnel lifecycle management.
#
# Quick start:
#   1. Run: pg-tunnel init
#   2. Edit ~/.config/pg-tunnel/config with your environment details
#   3. Run: pg-tunnel start
#
# See: pg-tunnel --help for full usage
# =============================================================================

# -- Constants & Defaults -----------------------------------------------------

readonly VERSION="2.0.0"
readonly CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/pg-tunnel"
readonly CONFIG_FILE="$CONFIG_DIR/config"
readonly SOCKET_DIR="$HOME/.pg-tunnel/sockets"
readonly SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_NAME="$(basename "$0")"

DEFAULT_ENV="prod"
VERBOSE=false
CUSTOM_CONFIG=""

# -- Color / Output Helpers ---------------------------------------------------

if [ -t 1 ]; then
    RED='\033[0;31m'
    GREEN='\033[0;32m'
    YELLOW='\033[0;33m'
    CYAN='\033[0;36m'
    BOLD='\033[1m'
    DIM='\033[2m'
    RESET='\033[0m'
else
    RED='' GREEN='' YELLOW='' CYAN='' BOLD='' DIM='' RESET=''
fi

info()    { printf "${CYAN}[info]${RESET} %s\n" "$*"; }
success() { printf "${GREEN}[ok]${RESET}   %s\n" "$*"; }
warn()    { printf "${YELLOW}[warn]${RESET} %s\n" "$*" >&2; }
error()   { printf "${RED}[err]${RESET}  %s\n" "$*" >&2; }
debug()   { $VERBOSE && printf "${DIM}[debug] %s${RESET}\n" "$*" || true; }
die()     { error "$*"; exit 1; }

# -- Dependency Checks --------------------------------------------------------

check_dependency() {
    local cmd="$1"
    local required="${2:-true}"
    if ! command -v "$cmd" &>/dev/null; then
        if [ "$required" = "true" ]; then
            die "'$cmd' is required but not found. Please install it."
        else
            warn "'$cmd' not found. Some features may be unavailable."
            return 1
        fi
    fi
    return 0
}

check_core_deps() {
    check_dependency "ssh" true
}

check_psql_dep() {
    check_dependency "psql" true
}

# -- Config Parsing -----------------------------------------------------------

# Parse an INI-style config file and load a specific section into CFG_* vars.
# Usage: load_config <file> <section>
load_config() {
    local file="$1"
    local target_section="$2"
    local in_section=false

    # Reset config values (defaults for optional keys)
    CFG_SSH_KEY=""
    CFG_SSH_USER=""
    CFG_SSH_HOST=""
    CFG_LOCAL_PORT=""
    CFG_DB_HOST=""
    CFG_DB_PORT="5432"
    CFG_DB_USER=""
    CFG_DB_NAME="postgres"
    CFG_SSL_MODE="require"

    [ ! -f "$file" ] && return 1

    while IFS= read -r line || [ -n "$line" ]; do
        # Strip leading/trailing whitespace
        line="${line#"${line%%[![:space:]]*}"}"
        line="${line%"${line##*[![:space:]]}"}"

        # Skip empty lines and comments
        [[ -z "$line" || "$line" == \#* ]] && continue

        # Section header: [name]
        if [[ "$line" =~ ^\[([a-zA-Z0-9_-]+)\]$ ]]; then
            if [ "${BASH_REMATCH[1]}" = "$target_section" ]; then
                in_section=true
            else
                $in_section && break
            fi
            continue
        fi

        # key=value (only within the target section)
        if $in_section && [[ "$line" =~ ^([a-zA-Z_][a-zA-Z0-9_]*)=(.*)$ ]]; then
            local key="${BASH_REMATCH[1]}"
            local value="${BASH_REMATCH[2]}"

            # Expand ~ and $HOME
            value="${value/#\~/$HOME}"
            value="${value//\$HOME/$HOME}"

            case "$key" in
                ssh_key)    CFG_SSH_KEY="$value" ;;
                ssh_user)   CFG_SSH_USER="$value" ;;
                ssh_host)   CFG_SSH_HOST="$value" ;;
                local_port) CFG_LOCAL_PORT="$value" ;;
                db_host)    CFG_DB_HOST="$value" ;;
                db_port)    CFG_DB_PORT="$value" ;;
                db_user)    CFG_DB_USER="$value" ;;
                db_name)    CFG_DB_NAME="$value" ;;
                ssl_mode)   CFG_SSL_MODE="$value" ;;
                *)          debug "Unknown config key: $key" ;;
            esac
        fi
    done < "$file"

    $in_section || return 1
    return 0
}

# List all [section] names in a config file.
list_environments() {
    local file="$1"
    [ ! -f "$file" ] && return 1

    while IFS= read -r line; do
        line="${line#"${line%%[![:space:]]*}"}"
        if [[ "$line" =~ ^\[([a-zA-Z0-9_-]+)\]$ ]]; then
            echo "${BASH_REMATCH[1]}"
        fi
    done < "$file"
}

# Validate that all required config values are present.
validate_config() {
    local env="$1"
    local missing=()

    [ -z "$CFG_SSH_KEY" ]    && missing+=("ssh_key")
    [ -z "$CFG_SSH_USER" ]   && missing+=("ssh_user")
    [ -z "$CFG_SSH_HOST" ]   && missing+=("ssh_host")
    [ -z "$CFG_LOCAL_PORT" ] && missing+=("local_port")
    [ -z "$CFG_DB_HOST" ]    && missing+=("db_host")
    [ -z "$CFG_DB_USER" ]    && missing+=("db_user")

    if [ ${#missing[@]} -gt 0 ]; then
        die "Environment '$env' is missing required config keys: ${missing[*]}"
    fi

    if [ ! -f "$CFG_SSH_KEY" ]; then
        die "SSH key not found: $CFG_SSH_KEY"
    fi
}

# Resolve config path: custom flag > project-local override > global.
resolve_config() {
    if [ -n "$CUSTOM_CONFIG" ]; then
        [ ! -f "$CUSTOM_CONFIG" ] && die "Config file not found: $CUSTOM_CONFIG"
        echo "$CUSTOM_CONFIG"
        return
    fi

    # Project-local override
    if [ -f ".pg-tunnel.conf" ]; then
        debug "Using project-local config: .pg-tunnel.conf"
        echo ".pg-tunnel.conf"
        return
    fi

    # Global config
    if [ -f "$CONFIG_FILE" ]; then
        debug "Using global config: $CONFIG_FILE"
        echo "$CONFIG_FILE"
        return
    fi

    die "No config file found. Run '$SCRIPT_NAME init' to create one, or use -c to specify a path."
}

# -- SSH ControlMaster Helpers ------------------------------------------------

socket_path() {
    echo "$SOCKET_DIR/$1"
}

is_tunnel_running() {
    local env="$1"
    local socket
    socket="$(socket_path "$env")"

    [ ! -S "$socket" ] && return 1

    ssh -S "$socket" -O check "${CFG_SSH_USER}@${CFG_SSH_HOST}" 2>/dev/null
}

# -- Command Implementations --------------------------------------------------

cmd_start() {
    local env="$1"

    if is_tunnel_running "$env"; then
        success "Tunnel '$env' is already running (localhost:$CFG_LOCAL_PORT)"
        return 0
    fi

    mkdir -p "$SOCKET_DIR"

    local socket
    socket="$(socket_path "$env")"

    info "Starting tunnel '$env' -> localhost:$CFG_LOCAL_PORT ..."
    debug "SSH:     ${CFG_SSH_USER}@${CFG_SSH_HOST}"
    debug "Forward: localhost:$CFG_LOCAL_PORT -> $CFG_DB_HOST:$CFG_DB_PORT"
    debug "Key:     $CFG_SSH_KEY"
    debug "Socket:  $socket"

    ssh -M -S "$socket" \
        -fN \
        -i "$CFG_SSH_KEY" \
        -L "$CFG_LOCAL_PORT:$CFG_DB_HOST:$CFG_DB_PORT" \
        -o ServerAliveInterval=60 \
        -o ServerAliveCountMax=3 \
        -o ExitOnForwardFailure=yes \
        -o ConnectTimeout=10 \
        "${CFG_SSH_USER}@${CFG_SSH_HOST}"

    if is_tunnel_running "$env"; then
        success "Tunnel '$env' started"
        info "PostgreSQL available at localhost:$CFG_LOCAL_PORT"
        printf "  ${DIM}Connection: postgres://%s@localhost:%s/%s?sslmode=%s${RESET}\n" \
            "$CFG_DB_USER" "$CFG_LOCAL_PORT" "$CFG_DB_NAME" "$CFG_SSL_MODE"
    else
        error "Tunnel failed to start. Re-run with -v for verbose output."
        return 1
    fi
}

cmd_stop() {
    local env="$1"
    local socket
    socket="$(socket_path "$env")"

    if ! is_tunnel_running "$env"; then
        warn "Tunnel '$env' is not running"
        return 0
    fi

    info "Stopping tunnel '$env' ..."
    ssh -S "$socket" -O exit "${CFG_SSH_USER}@${CFG_SSH_HOST}" 2>/dev/null || true
    success "Tunnel '$env' stopped"
}

cmd_restart() {
    local env="$1"
    cmd_stop "$env"
    sleep 1
    cmd_start "$env"
}

cmd_status() {
    local env="$1"

    if is_tunnel_running "$env"; then
        success "Tunnel '$env' is running"
        printf "  %-14s %s\n" "Local port:"  "localhost:$CFG_LOCAL_PORT"
        printf "  %-14s %s\n" "Remote DB:"   "$CFG_DB_HOST:$CFG_DB_PORT"
        printf "  %-14s %s\n" "SSH host:"    "${CFG_SSH_USER}@${CFG_SSH_HOST}"
        printf "  %-14s %s\n" "DB user:"     "$CFG_DB_USER"

        if command -v lsof &>/dev/null; then
            if lsof -i :"$CFG_LOCAL_PORT" &>/dev/null; then
                printf "  %-14s ${GREEN}listening${RESET}\n" "Port status:"
            else
                printf "  %-14s ${YELLOW}not listening${RESET}\n" "Port status:"
            fi
        fi
    else
        warn "Tunnel '$env' is not running"
    fi
}

cmd_test() {
    local env="$1"
    check_psql_dep

    if ! is_tunnel_running "$env"; then
        die "Tunnel '$env' is not running. Start it first: $SCRIPT_NAME start -e $env"
    fi

    info "Testing PostgreSQL connection ($env) ..."

    local conn_string="postgres://$CFG_DB_USER@localhost:$CFG_LOCAL_PORT/$CFG_DB_NAME?sslmode=$CFG_SSL_MODE"

    # psql resolves passwords automatically: PGPASSWORD env var > ~/.pgpass > interactive prompt
    if psql "$conn_string" -c "SELECT version();"; then
        success "Connection test passed"
    else
        error "Connection test failed. Check credentials and tunnel status."
        return 1
    fi
}

cmd_connect() {
    local env="$1"
    check_psql_dep

    if ! is_tunnel_running "$env"; then
        die "Tunnel '$env' is not running. Start it first: $SCRIPT_NAME start -e $env"
    fi

    info "Connecting to $CFG_DB_NAME on '$env' (localhost:$CFG_LOCAL_PORT) ..."

    local conn_string="postgres://$CFG_DB_USER@localhost:$CFG_LOCAL_PORT/$CFG_DB_NAME?sslmode=$CFG_SSL_MODE"

    # psql resolves passwords automatically: PGPASSWORD env var > ~/.pgpass > interactive prompt
    psql "$conn_string"
}

cmd_list() {
    local config_file
    config_file="$(resolve_config)"

    local envs
    envs="$(list_environments "$config_file")"

    if [ -z "$envs" ]; then
        warn "No environments configured in $config_file"
        return 1
    fi

    printf "${BOLD}%-16s %-10s %-14s %s${RESET}\n" "ENVIRONMENT" "STATUS" "LOCAL PORT" "REMOTE DB HOST"
    printf "%-16s %-10s %-14s %s\n" "───────────────" "────────" "────────────" "──────────────────────────────"

    while IFS= read -r env; do
        if load_config "$config_file" "$env"; then
            local status_label status_color
            if is_tunnel_running "$env" 2>/dev/null; then
                status_label="running"
                status_color="$GREEN"
            else
                status_label="stopped"
                status_color="$DIM"
            fi
            printf "%-16s ${status_color}%-10s${RESET} %-14s %s\n" \
                "$env" "$status_label" "$CFG_LOCAL_PORT" "$CFG_DB_HOST"
        else
            printf "%-16s ${RED}%-10s${RESET} %-14s %s\n" \
                "$env" "invalid" "-" "-"
        fi
    done <<< "$envs"
}

cmd_init() {
    info "Initializing pg-tunnel configuration ..."

    if [ -f "$CONFIG_FILE" ]; then
        warn "Config file already exists: $CONFIG_FILE"
        printf "  Overwrite? [y/N] "
        read -r confirm
        if [[ ! "$confirm" =~ ^[Yy]$ ]]; then
            info "Aborted."
            return 0
        fi
    fi

    mkdir -p "$CONFIG_DIR"

    # Prefer the example template shipped alongside this script
    local example_config="${SCRIPT_DIR}/pg-tunnel.conf.example"
    if [ -f "$example_config" ]; then
        cp "$example_config" "$CONFIG_FILE"
        success "Config created from template: $CONFIG_FILE"
    else
        # Fallback: generate a minimal template inline
        cat > "$CONFIG_FILE" << 'TEMPLATE'
# pg-tunnel configuration
# Each [section] defines an environment you can tunnel to.
# Run 'pg-tunnel list' to see all configured environments.
#
# Required keys: ssh_key, ssh_user, ssh_host, local_port, db_host, db_user
# Optional keys: db_port (default: 5432), db_name (default: postgres), ssl_mode (default: require)

[prod]
ssh_key=$HOME/path/to/your/prod-key.pem
ssh_user=your-ssh-user
ssh_host=0.0.0.0
local_port=5435
db_host=your-db.postgres.database.azure.com
db_port=5432
db_user=your-db-user
db_name=postgres
ssl_mode=require

[staging]
ssh_key=$HOME/path/to/your/staging-key.pem
ssh_user=your-ssh-user
ssh_host=0.0.0.0
local_port=5436
db_host=your-staging-db.postgres.database.azure.com
db_port=5432
db_user=your-db-user
db_name=postgres
ssl_mode=require
TEMPLATE
        success "Config template created: $CONFIG_FILE"
    fi

    echo
    info "Next steps:"
    printf "  1. Edit the config with your environment details:\n"
    printf "     ${BOLD}\$EDITOR %s${RESET}\n" "$CONFIG_FILE"
    echo
    printf "  2. (Recommended) Set up ~/.pgpass to avoid password prompts:\n"
    printf "     ${DIM}# Format: hostname:port:database:username:password${RESET}\n"
    printf "     ${DIM}localhost:5435:postgres:myuser:mypassword${RESET}\n"
    printf "     ${DIM}chmod 600 ~/.pgpass${RESET}\n"
    echo
    printf "  3. Start a tunnel:\n"
    printf "     ${BOLD}%s start${RESET}\n" "$SCRIPT_NAME"
}

# -- Help / Usage -------------------------------------------------------------

show_help() {
    cat << EOF
${BOLD}pg-tunnel${RESET} - PostgreSQL SSH Tunnel Manager v${VERSION}

${BOLD}USAGE${RESET}
    $SCRIPT_NAME <command> [options]

${BOLD}COMMANDS${RESET}
    start       Start the SSH tunnel
    stop        Stop the SSH tunnel
    restart     Restart the SSH tunnel
    status      Show tunnel status and connection details
    test        Test the PostgreSQL connection through the tunnel
    connect     Open an interactive psql session through the tunnel
    list        List all configured environments and their status
    init        Create a config file from the template

${BOLD}OPTIONS${RESET}
    -e, --env ENV       Target environment (default: ${DEFAULT_ENV})
    -c, --config FILE   Use a custom config file
    -v, --verbose       Enable verbose output
    -h, --help          Show this help message
    --version           Show version

${BOLD}EXAMPLES${RESET}
    $SCRIPT_NAME start                  Start tunnel to ${DEFAULT_ENV}
    $SCRIPT_NAME start -e staging       Start tunnel to staging
    $SCRIPT_NAME status -e staging      Check staging tunnel status
    $SCRIPT_NAME list                   Show all environments
    $SCRIPT_NAME connect                Interactive psql to ${DEFAULT_ENV}
    $SCRIPT_NAME init                   Set up config file

${BOLD}CONFIGURATION${RESET}
    Global config:   ${CONFIG_FILE}
    Project config:  .pg-tunnel.conf  (in project root, overrides global)
    SSH sockets:     ${SOCKET_DIR}/

    Config resolution order:
      1. -c/--config flag   (explicit path)
      2. .pg-tunnel.conf    (project-local override)
      3. ~/.config/pg-tunnel/config  (global)

${BOLD}PASSWORD HANDLING${RESET}
    Passwords are resolved by psql in this order:
      1. PGPASSWORD environment variable
      2. ~/.pgpass file  (recommended -- see 'man pgpass')
      3. Interactive prompt  (fallback)

EOF
}

# -- Argument Parsing ---------------------------------------------------------

parse_args() {
    COMMAND=""
    local env="$DEFAULT_ENV"

    while [ $# -gt 0 ]; do
        case "$1" in
            -e|--env)
                [ -z "${2:-}" ] && die "Option $1 requires an argument."
                env="$2"; shift 2 ;;
            -c|--config)
                [ -z "${2:-}" ] && die "Option $1 requires an argument."
                CUSTOM_CONFIG="$2"; shift 2 ;;
            -v|--verbose)
                VERBOSE=true; shift ;;
            -h|--help)
                show_help; exit 0 ;;
            --version)
                echo "pg-tunnel v$VERSION"; exit 0 ;;
            -*)
                die "Unknown option: $1  (see --help)" ;;
            *)
                [ -n "$COMMAND" ] && die "Unexpected argument: $1  (see --help)"
                COMMAND="$1"; shift ;;
        esac
    done

    ENVIRONMENT="$env"
}

# -- Main ---------------------------------------------------------------------

main() {
    parse_args "$@"

    # Commands that need no config
    case "${COMMAND:-}" in
        init) cmd_init; return ;;
        help) show_help; return ;;
        "")   show_help; return ;;
    esac

    check_core_deps

    # 'list' loads config per-env internally
    if [ "$COMMAND" = "list" ]; then
        cmd_list
        return
    fi

    # All remaining commands need a loaded & validated environment
    local config_file
    config_file="$(resolve_config)"

    if ! load_config "$config_file" "$ENVIRONMENT"; then
        local available
        available="$(list_environments "$config_file" | tr '\n' ', ' | sed 's/,$//')"
        die "Environment '$ENVIRONMENT' not found in $config_file. Available: ${available:-none}"
    fi

    validate_config "$ENVIRONMENT"
    debug "Config loaded for '$ENVIRONMENT' from $config_file"

    case "$COMMAND" in
        start)   cmd_start "$ENVIRONMENT" ;;
        stop)    cmd_stop "$ENVIRONMENT" ;;
        restart) cmd_restart "$ENVIRONMENT" ;;
        status)  cmd_status "$ENVIRONMENT" ;;
        test)    cmd_test "$ENVIRONMENT" ;;
        connect) cmd_connect "$ENVIRONMENT" ;;
        *)       die "Unknown command: $COMMAND  (see --help)" ;;
    esac
}

main "$@"
