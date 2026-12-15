<template>
  <div class="d-flex justify-content-center align-items-center min-vh-100 bg-light">
    <div class="card p-4 shadow-sm" style="width: 400px;">
      <h2 class="text-center mb-4">{{ $t('Login') }}</h2>
      <div v-if="availableCompanies !== null" data-i18n-skip>
        <p>{{ languageState.locale === 'en' ? 'Access to this company is suspended.' : 'Доступ к этой компании приостановлен.' }}</p>
        <button v-for="item in availableCompanies" :key="item.company_id" type="button" class="btn btn-primary w-100 mb-2" @click="switchCompany(item.company_id)">{{ item.company__name }}</button>
        <button type="button" class="btn btn-link" @click="availableCompanies = null">{{ $t('Login') }}</button>
      </div>
      <form v-else @submit.prevent="login">
        <div class="mb-3">
          <label for="email" class="form-label">{{ $t('Email') }}<span class="required-marker" aria-hidden="true">*</span></label>
          <input v-model="form.email" type="email" class="form-control" id="email"
                 :class="{ 'is-invalid': errors.email }">
          <div class="invalid-feedback" v-if="errors.email">{{ $t('Valid email is required.') }}</div>
        </div>

        <div class="mb-3 position-relative">
          <label for="password" class="form-label">{{ $t('Password') }}<span class="required-marker" aria-hidden="true">*</span></label>
          <div class="input-group">
            <input
                :type="showPassword ? 'text' : 'password'"
                v-model="form.password"
                class="form-control"
                id="password"
                :class="{ 'is-invalid': errors.password }"
            >
            <button type="button" class="btn btn-outline-secondary" @click="showPassword = !showPassword">
              <i :class="showPassword ? 'bi bi-eye-slash' : 'bi bi-eye'"></i>
            </button>
          </div>
          <div class="invalid-feedback" v-if="errors.password">{{ $t('Password is required.') }}</div>
        </div>

        <button type="submit" class="btn btn-primary w-100">{{ $t('Login') }}</button>
        <p class="text-center mt-3">
          <router-link to="/forgot-password">{{ $t('Forgot password?') }}</router-link>
        </p>
        <p class="text-center mt-3">
          <router-link to="/register">{{ $t('Register') }}</router-link>
        </p>
      </form>

      <p v-if="serverError" class="text-danger text-center mt-3">{{ serverError }}</p>
    </div>
  </div>
</template>

<script>
import { languageState } from '../i18n'
import axios, { AUTH_SESSION_KEY } from '../axios'
import { firstAllowedRoute, loadCurrentUser } from '../access'

export default {
  name: 'LoginPage',
  data() {
    return {
      availableCompanies: null, languageState,
      form: {
        email: '',
        password: ''
      },
      errors: {},
      serverError: '',
      showPassword: false
    }
  },
  methods: {
    loginError(err) {
      const ru = languageState.locale === 'ru'
      if (err.code === 'ERR_NETWORK' || err.code === 'ECONNABORTED') {
        return ru ? 'Не удалось подключиться к серверу. Проверьте соединение и повторите вход.' : 'Cannot reach the server. Check your connection and try again.'
      }
      if (err.response?.status >= 500) {
        return ru ? 'Ошибка сервера. Попробуйте войти позже.' : 'Server error. Try signing in later.'
      }
      return err.response?.data?.detail || this.$t('Login failed.')
    },
    async switchCompany(company_id) {
      try {
        await axios.post('/api/auth/switch-company/', {company_id})
        await this.finishLogin()
      } catch (err) { this.serverError = this.loginError(err) }
    },
    async finishLogin() {
      localStorage.setItem(AUTH_SESSION_KEY, '1')
      sessionStorage.clear()
      const user = await loadCurrentUser({force: true})
      this.$router.push(this.$route.query.next || firstAllowedRoute(user))
    },
    async login() {
      this.errors = {}
      this.serverError = ''

      if (!this.form.email || !this.form.email.includes('@')) this.errors.email = true
      if (!this.form.password) this.errors.password = true

      if (Object.keys(this.errors).length) return

      this.form.email = this.form.email.toLowerCase()

      try {
        const {data} = await axios.post('/api/auth/login/', this.form)
        localStorage.removeItem('access_token')
        localStorage.removeItem('refresh_token')
        if (data.available_companies) {
          this.form.password = ''
          this.availableCompanies = data.available_companies
          return
        }
        await this.finishLogin()
      } catch (err) {
        this.serverError = this.loginError(err)
      }
    }
  }
}
</script>

<style scoped>
input[title]:hover::after {
  content: attr(title);
  position: absolute;
  top: 100%;
  left: 0;
  background: #000;
  color: white;
  padding: 4px 8px;
  font-size: 0.75rem;
  border-radius: 4px;
  white-space: pre-line;
  z-index: 10;
}
</style>
