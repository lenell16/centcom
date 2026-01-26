#!/usr/bin/env bash
# gh-librarian: CLI wrapper mimicking the Librarian's GitHub tools
# Usage: gh-librarian <command> [options]

set -euo pipefail

# Parse repository URL into owner/repo format
parse_repo() {
    local repo="$1"
    echo "$repo" | sed -E 's|https?://github.com/||' | sed 's|\.git$||' | sed 's|/$||'
}

# commit_search - Search commits in a repository
cmd_commit_search() {
    local repo="" query="" author="" path="" since="" until="" limit=50
    
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --repo) repo="$2"; shift 2 ;;
            --query) query="$2"; shift 2 ;;
            --author) author="$2"; shift 2 ;;
            --path) path="$2"; shift 2 ;;
            --since) since="$2"; shift 2 ;;
            --until) until="$2"; shift 2 ;;
            --limit) limit="$2"; shift 2 ;;
            *) echo "Unknown option: $1" >&2; exit 1 ;;
        esac
    done
    
    [[ -z "$repo" ]] && { echo "Error: --repo required" >&2; exit 1; }
    
    local owner_repo
    owner_repo=$(parse_repo "$repo")
    
    # Build query string
    local qs="per_page=$limit"
    [[ -n "$author" ]] && qs="$qs&author=$author"
    [[ -n "$since" ]] && qs="$qs&since=$since"
    [[ -n "$until" ]] && qs="$qs&until=$until"
    [[ -n "$path" ]] && qs="$qs&path=$path"
    
    local results
    results=$(gh api "repos/$owner_repo/commits?$qs" 2>/dev/null)
    
    # Filter by query if provided
    if [[ -n "$query" ]]; then
        results=$(echo "$results" | jq --arg q "$query" '[.[] | select(.commit.message | test($q; "i"))]')
    fi
    
    echo "$results" | jq '[.[] | {
        sha: .sha,
        message: .commit.message,
        author: .commit.author.name,
        email: .commit.author.email,
        date: .commit.author.date
    }]'
}

# diff - Compare two commits/branches/tags
cmd_diff() {
    local repo="" base="" head="" include_patches=false
    
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --repo) repo="$2"; shift 2 ;;
            --base) base="$2"; shift 2 ;;
            --head) head="$2"; shift 2 ;;
            --patches) include_patches=true; shift ;;
            *) echo "Unknown option: $1" >&2; exit 1 ;;
        esac
    done
    
    [[ -z "$repo" ]] && { echo "Error: --repo required" >&2; exit 1; }
    [[ -z "$base" ]] && { echo "Error: --base required" >&2; exit 1; }
    [[ -z "$head" ]] && { echo "Error: --head required" >&2; exit 1; }
    
    local owner_repo
    owner_repo=$(parse_repo "$repo")
    
    local result
    result=$(gh api "repos/$owner_repo/compare/$base...$head" 2>/dev/null)
    
    if [[ "$include_patches" == true ]]; then
        echo "$result" | jq '.files[] | {
            filename,
            status,
            additions,
            deletions,
            changes,
            patch: (.patch // "binary or too large" | .[0:4000])
        }'
    else
        echo "$result" | jq '{
            ahead_by: .ahead_by,
            behind_by: .behind_by,
            total_commits: .total_commits,
            files: [.files[] | {filename, status, additions, deletions, changes}]
        }'
    fi
}

# glob_github - Find files matching a glob pattern
cmd_glob() {
    local repo="" pattern="" limit=100 branch="HEAD"
    
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --repo) repo="$2"; shift 2 ;;
            --pattern) pattern="$2"; shift 2 ;;
            --limit) limit="$2"; shift 2 ;;
            --branch) branch="$2"; shift 2 ;;
            *) echo "Unknown option: $1" >&2; exit 1 ;;
        esac
    done
    
    [[ -z "$repo" ]] && { echo "Error: --repo required" >&2; exit 1; }
    [[ -z "$pattern" ]] && { echo "Error: --pattern required" >&2; exit 1; }
    
    local owner_repo
    owner_repo=$(parse_repo "$repo")
    
    # Get default branch if HEAD
    if [[ "$branch" == "HEAD" ]]; then
        branch=$(gh api "repos/$owner_repo" --jq '.default_branch' 2>/dev/null)
    fi
    
    # Convert glob to regex
    local regex
    regex=$(echo "$pattern" | sed 's/\./\\./g' | sed 's/\*\*/DOUBLESTAR/g' | sed 's/\*/.*/g' | sed 's/DOUBLESTAR/.*/g')
    
    gh api "repos/$owner_repo/git/trees/$branch?recursive=1" 2>/dev/null | \
        jq -r --arg regex "$regex" --argjson limit "$limit" \
        '[.tree[] | select(.type == "blob") | select(.path | test($regex)) | .path] | .[0:$limit][]'
}

# list_directory - List contents of a directory
cmd_ls() {
    local repo="" path="" limit=100 branch=""
    
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --repo) repo="$2"; shift 2 ;;
            --path) path="$2"; shift 2 ;;
            --limit) limit="$2"; shift 2 ;;
            --branch) branch="$2"; shift 2 ;;
            *) echo "Unknown option: $1" >&2; exit 1 ;;
        esac
    done
    
    [[ -z "$repo" ]] && { echo "Error: --repo required" >&2; exit 1; }
    
    local owner_repo
    owner_repo=$(parse_repo "$repo")
    
    # Get default branch if not specified
    if [[ -z "$branch" ]]; then
        branch=$(gh api "repos/$owner_repo" --jq '.default_branch' 2>/dev/null)
    fi
    
    # Use git trees API which works better for large repos
    local tree_path="${path:-.}"
    gh api "repos/$owner_repo/git/trees/$branch?recursive=1" 2>/dev/null | \
        jq -r --arg path "$path" --argjson limit "$limit" '
        .tree[] | 
        select(
            if $path == "" then 
                (.path | contains("/") | not)
            else 
                (.path | startswith($path + "/")) and 
                ((.path | ltrimstr($path + "/")) | contains("/") | not)
            end
        ) | 
        {name: (.path | split("/") | last), type, path, size}
    ' | jq -s ".[0:$limit]"
}

# list_repositories - List/search repositories
cmd_repos() {
    local pattern="" org="" language="" limit=30
    
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --pattern) pattern="$2"; shift 2 ;;
            --org) org="$2"; shift 2 ;;
            --language) language="$2"; shift 2 ;;
            --limit) limit="$2"; shift 2 ;;
            *) echo "Unknown option: $1" >&2; exit 1 ;;
        esac
    done
    
    if [[ -n "$org" ]]; then
        local results
        results=$(gh repo list "$org" --limit "$limit" --json name,description,stargazerCount,primaryLanguage,url 2>/dev/null)
        
        if [[ -n "$pattern" ]]; then
            results=$(echo "$results" | jq --arg p "$pattern" '[.[] | select(.name | test($p; "i"))]')
        fi
        if [[ -n "$language" ]]; then
            results=$(echo "$results" | jq --arg l "$language" '[.[] | select(.primaryLanguage.name // "" | test($l; "i"))]')
        fi
        echo "$results" | jq '[.[] | {name, description, stars: .stargazerCount, language: .primaryLanguage.name, url}]'
    else
        local query=""
        [[ -n "$pattern" ]] && query="$pattern in:name"
        [[ -n "$language" ]] && query="$query language:$language"
        
        gh search repos ${query:+"$query"} --limit "$limit" --json fullName,description,stargazersCount,url 2>/dev/null
    fi
}

# read_github - Read file contents
cmd_read() {
    local repo="" path="" start="" end=""
    
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --repo) repo="$2"; shift 2 ;;
            --path) path="$2"; shift 2 ;;
            --range) start="$2"; end="$3"; shift 3 ;;
            *) echo "Unknown option: $1" >&2; exit 1 ;;
        esac
    done
    
    [[ -z "$repo" ]] && { echo "Error: --repo required" >&2; exit 1; }
    [[ -z "$path" ]] && { echo "Error: --path required" >&2; exit 1; }
    
    local owner_repo
    owner_repo=$(parse_repo "$repo")
    
    local content
    content=$(gh api "repos/$owner_repo/contents/$path" --jq '.content' 2>/dev/null | base64 -d)
    
    if [[ -n "$start" && -n "$end" ]]; then
        echo "$content" | sed -n "${start},${end}p" | nl -ba
    else
        echo "$content" | nl -ba
    fi
}

# search_github - Search code in repository
cmd_search() {
    local repo="" pattern="" path="" limit=30
    
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --repo) repo="$2"; shift 2 ;;
            --pattern) pattern="$2"; shift 2 ;;
            --path) path="$2"; shift 2 ;;
            --limit) limit="$2"; shift 2 ;;
            *) echo "Unknown option: $1" >&2; exit 1 ;;
        esac
    done
    
    [[ -z "$repo" ]] && { echo "Error: --repo required" >&2; exit 1; }
    [[ -z "$pattern" ]] && { echo "Error: --pattern required" >&2; exit 1; }
    
    local owner_repo
    owner_repo=$(parse_repo "$repo")
    
    local query="$pattern repo:$owner_repo"
    [[ -n "$path" ]] && query="$query path:$path"
    
    gh search code "$query" --limit "$limit" --json path,repository,textMatches 2>/dev/null | \
        jq '[.[] | {
            path: .path,
            repo: .repository.fullName,
            matches: [.textMatches[]? | {fragment, lineNumber: .lineNumber}]
        }]'
}

# Help
cmd_help() {
    cat <<EOF
gh-librarian: CLI wrapper mimicking the Librarian's GitHub tools

Commands:
  commit_search   Search commits in a repository
  diff            Compare two commits/branches/tags
  glob            Find files matching a glob pattern
  ls              List directory contents
  repos           List/search repositories
  read            Read file contents
  search          Search code in repository

Examples:
  gh-librarian commit_search --repo https://github.com/owner/repo --author "john" --limit 10
  gh-librarian diff --repo owner/repo --base main --head feature --patches
  gh-librarian glob --repo owner/repo --pattern "**/*.ts"
  gh-librarian ls --repo owner/repo --path src
  gh-librarian repos --org sourcegraph --language go --limit 20
  gh-librarian read --repo owner/repo --path README.md --range 1 50
  gh-librarian search --repo owner/repo --pattern "function authenticate" --limit 10
EOF
}

# Main dispatcher
case "${1:-help}" in
    commit_search) shift; cmd_commit_search "$@" ;;
    diff) shift; cmd_diff "$@" ;;
    glob) shift; cmd_glob "$@" ;;
    ls) shift; cmd_ls "$@" ;;
    repos) shift; cmd_repos "$@" ;;
    read) shift; cmd_read "$@" ;;
    search) shift; cmd_search "$@" ;;
    help|--help|-h) cmd_help ;;
    *) echo "Unknown command: $1" >&2; cmd_help; exit 1 ;;
esac
