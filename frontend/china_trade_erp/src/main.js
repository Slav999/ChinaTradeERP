import { createApp } from 'vue'
import App from './App.vue'
import HelpHint from './components/HelpHint.vue'
import HelpNextStep from './components/HelpNextStep.vue'
import DirectoryExportButton from './components/DirectoryExportButton.vue'
import ImportPreviewButton from './components/ImportPreviewButton.vue'
import router from './router'
import { installI18n, refreshTranslations } from './i18n'
import './styles/custom.scss'
import 'bootstrap/dist/js/bootstrap.bundle';

const app = createApp(App)
app.component('HelpHint', HelpHint)
app.component('HelpNextStep', HelpNextStep)
app.component('ImportPreviewButton', ImportPreviewButton)
app.component('DirectoryExportButton', DirectoryExportButton)
installI18n(app)
router.afterEach(refreshTranslations)
app.use(router)
router.isReady().then(() => app.mount('#app'))
