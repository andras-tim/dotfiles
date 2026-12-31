# herdr instead of a plain shell on the console and in the terminal emulators, where herdr is installed. First, so a
# shell that becomes herdr does not load the rest. A plain shell once: HERDR_AUTOSTART=0 alacritty; ssh, root, VS Code
# and shells inside tmux always get one.
if (( $+commands[herdr] )); then
    if [[ -n ${HERDR_ENV} ]]; then
        # The panes have the environment of the first herdr start: after a console login no display, after a new
        # graphical login the old one
        (( $+commands[systemctl] )) && () {
            local line
            for line in ${(f)"$(timeout 2 systemctl --user show-environment 2>/dev/null)"}; do
                [[ ${line} == (DISPLAY|WAYLAND_DISPLAY|XAUTHORITY)=* ]] && export "${line}"
            done
        }
    elif [[ -z ${TMUX}${SSH_CONNECTION} && ${HERDR_AUTOSTART} != 0 && ${EUID} != 0 && -t 0 && -t 1 \
        && -r /proc/${PPID}/comm && "$(</proc/${PPID}/comm)" == (login|alacritty|ghostty|konsole|xterm) ]]; then
        # No exec: when herdr cannot start, this shell stays usable
        herdr && exit
    fi
fi

# Path to your oh-my-zsh configuration.
export ZSH=${HOME}/.oh-my-zsh

# Set name of the theme to load.
# Look in ${HOME}/.oh-my-zsh/themes/
# Optionally, if you set this to "random", it'll load a random theme each
# time that oh-my-zsh is loaded.
export ZSH_THEME=bash

# Set to this to use case-sensitive completion
export CASE_SENSITIVE="true"

# Comment this out to disable weekly auto-update checks
export DISABLE_AUTO_UPDATE="true"

# Uncomment following line if you want to disable colors in ls
# export DISABLE_LS_COLORS="true"

# Uncomment following line if you want to disable autosetting terminal title.
# export DISABLE_AUTO_TITLE="true"

# History settings
export HISTSIZE='100000'
export SAVEHIST='100000'

# Config for zsh/fzf History Search
export ZSH_FZF_HISTORY_SEARCH_BIND='^f'
export ZSH_FZF_HISTORY_SEARCH_EVENT_NUMBERS='0'
export ZSH_FZF_HISTORY_SEARCH_DATES_IN_SEARCH='0'
export ZSH_FZF_HISTORY_SEARCH_REMOVE_DUPLICATES='1'
export ZSH_FZF_HISTORY_SEARCH_FZF_ARGS='--multi --no-mouse --height 40%'

# Which plugins would you like to load? (plugins can be found in ${HOME}/.oh-my-zsh/plugins/*)
# Example format: plugins=(rails git textmate ruby lighthouse)
plugins=(
    #colorize
    command-not-found
    compleat
    docker
    docker-compose
    git
    kubectl
    pip
    #zsh-autocomplete
    zsh-autosuggestions
    zsh-fzf-history-search
)

source "${ZSH}/oh-my-zsh.sh"

# Customize to your needs...
bindkey '3C' forward-word
bindkey '3D' backward-word
bindkey '5C' forward-word
bindkey '5D' backward-word

# Config
unsetopt auto_menu
unsetopt correct_all
unsetopt bang_hist
setopt check_jobs
setopt interactive_comments
setopt notify

# Import myrc
source "${HOME}/.myrc"

export PERL_LOCAL_LIB_ROOT="${HOME}/perl5"
export PERL_MB_OPT="--install_base ${HOME}/perl5"
export PERL_MM_OPT="INSTALL_BASE=${HOME}/perl5"
export PERL5LIB="${HOME}/perl5/lib/perl5/x86_64-linux-gnu-thread-multi:${HOME}/perl5/lib/perl5"
export PATH="${HOME}/perl5/bin:$PATH"

# Auto-completes
autoload -U +X bashcompinit && bashcompinit

if [ -x /usr/bin/terraform ]; then
    complete -o nospace -C /usr/bin/terraform terraform
fi
