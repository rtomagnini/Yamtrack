document.addEventListener('alpine:init', () => {
  Alpine.data('mediaCardActions', () => ({
    actionsOpen: false,
    posterTapped: false,
    posterHovered: false,
    posterPointer: '',
    trackOpen: false,
    listsOpen: false,
    historyOpen: false,

    init() {
      for (const name of ['trackOpen', 'listsOpen', 'historyOpen']) {
        this.$watch(name, open => {
          if (!open) this.$refs.actions.focus({ preventScroll: true });
        });
      }
    },

    handlePosterClick(event) {
      const usesTouch = ['touch', 'pen'].includes(this.posterPointer)
        || matchMedia('(hover: none), (pointer: coarse)').matches;
      if (this.posterTapped || !usesTouch || event.detail === 0
          || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      this.posterTapped = true;
    },

    dismissPosterActions() {
      this.closeActions();
      this.posterTapped = false;
    },

    toggleActions() {
      if (this.actionsOpen) return this.closeActions();
      const menu = this.$refs.actionMenu;
      this.actionsOpen = true;
      if (matchMedia('(max-width: 47.99rem)').matches) menu.showModal();
      else menu.show();
      this.$refs.firstAction.focus({preventScroll:true});
    },

    closeBackdrop(event) {
      const rect = this.$refs.actionMenu.getBoundingClientRect();
      if (event.clientY < rect.top || event.clientX < rect.left || event.clientX > rect.right) {
        this.closeActions(true);
      }
    },

    closeActions(refocus = false) {
      if (!this.actionsOpen) return;
      this.actionsOpen = false;
      this.$refs.actionMenu.close();
      if (refocus) this.$refs.actions.focus({preventScroll:true});
    },

    closeActionsOnEscape(event) {
      if (!this.actionsOpen) return;
      event.stopPropagation();
      this.closeActions(true);
    },

    openDialog(name) {
      this.closeActions();
      this[`${name}Open`] = true;
      this.$nextTick(() => this.$refs[`${name}Dialog`].focus());
    },
  }));
});
