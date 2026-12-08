import {defineConfig} from '../frontend/node_modules/vite/dist/node/index.js'
import vue from '../frontend/node_modules/@vitejs/plugin-vue/dist/index.mjs'
import {mobilePwa} from './pwa-build.mjs'
import {mobileApiDevelopment} from './dev-api.mjs'
export default defineConfig({base:'/mobile/',plugins:[vue(),mobileApiDevelopment(),mobilePwa()],resolve:{alias:{vue:new URL('../frontend/node_modules/vue/dist/vue.esm-bundler.js',import.meta.url).pathname}},server:{host:'127.0.0.1',port:5176,strictPort:true,proxy:{'/api':process.env.ERP_MOBILE_API_PROXY||'http://127.0.0.1:8788'}}})
