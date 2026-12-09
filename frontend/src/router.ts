import { createRouter, createWebHistory } from 'vue-router'

import DocumentsView from '@/views/DocumentsView.vue'
import LibraryView from '@/views/LibraryView.vue'
import ToolsView from '@/views/ToolsView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/documents' },
    { path: '/documents', name: 'documents', component: DocumentsView },
    { path: '/library', name: 'library', component: LibraryView },
    { path: '/tools', name: 'tools', component: ToolsView },
    { path: '/:pathMatch(.*)*', redirect: '/documents' },
  ],
})
