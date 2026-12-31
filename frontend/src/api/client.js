import axios from 'axios'

const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

const client = axios.create({ baseURL: BASE_URL })

// Attach JWT token to every request
client.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// Redirect to login on 401
client.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401 && !err.config?.url?.includes('/auth/login')) {
      localStorage.removeItem('token')
      window.location.href = '/login'
    }
    return Promise.reject(err)
  }
)

export const api = {
  // Auth
  login: (username, password) => {
    const form = new URLSearchParams({ username, password })
    return client.post('/auth/login', form)
  },
  me: () => client.get('/auth/me'),

  // Shipments
  getAtRisk: (params) => client.get('/shipments/at-risk', { params }),
  getSummary: () => client.get('/shipments/summary'),
  getShipment: (id) => client.get(`/shipments/${id}`),

  // Lanes
  getLanes: () => client.get('/lanes/'),
  getLanePerformance: (code) => client.get(`/lanes/${code}/performance`),

  // Data quality
  getQuality: () => client.get('/quality/latest'),

  // Mitigations
  recommend: (shipmentId) => client.post(`/mitigations/${shipmentId}/recommend`),
  approve: (id, approved, notes) =>
    client.post(`/mitigations/${id}/approve`, { approved, notes }),
  listMitigations: (status) =>
    client.get('/mitigations/', { params: status ? { status_filter: status } : {} }),

  // Chat
  chat: (question, document) => client.post('/chat/', { question, document: document || null }),

  // Health
  health: () => client.get('/health'),
}

export default client
