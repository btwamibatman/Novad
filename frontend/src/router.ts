import { createRouter, createWebHistory } from 'vue-router'

import DocumentsView from '@/views/DocumentsView.vue'

// Documents is the landing page and stays in the main bundle; the other screens load on first visit.
const CasesView = () => import('@/views/CasesView.vue')
const LibraryView = () => import('@/views/LibraryView.vue')
const ToolsView = () => import('@/views/ToolsView.vue')

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/documents' },
    { path: '/documents', name: 'documents', component: DocumentsView },
    { path: '/cases', name: 'cases', component: CasesView },
    { path: '/cases/:id', name: 'case', component: CasesView },
    { path: '/library', name: 'library', component: LibraryView },
    { path: '/tools', name: 'tools', component: ToolsView },
    { path: '/:pathMatch(.*)*', redirect: '/documents' },
  ],
})
