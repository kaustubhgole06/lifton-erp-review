import {defineConfig} from 'vite'
import tailwind from '@tailwindcss/vite'
export default defineConfig({plugins:[tailwind()],server:{strictPort:true,proxy:{'/api':process.env.API_TARGET||'http://127.0.0.1:8000'},fs:{deny:['.env','.env.*','*.{crt,pem}','**/.git/**']}}})
