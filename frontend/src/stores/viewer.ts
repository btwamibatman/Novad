import { defineStore } from 'pinia'

export interface ViewerTarget {
  documentId: number
  page?: number | null
  quote?: string | null
  name?: string | null
}

interface ViewerState {
  target: ViewerTarget | null
  /** Bumped on every open, so opening the same citation twice still re-runs the search. */
  revision: number
}

export const useViewerStore = defineStore('viewer', {
  state: (): ViewerState => ({ target: null, revision: 0 }),
  getters: {
    isOpen: (state) => state.target !== null,
  },
  actions: {
    open(target: ViewerTarget): void {
      this.target = { ...target }
      this.revision += 1
    },
    close(): void {
      this.target = null
    },
  },
})
