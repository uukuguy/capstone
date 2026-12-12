import {defineConfig} from 'vite'
import react from '@vitejs/plugin-react'
import {resolve} from 'node:path'

export default defineConfig({
  plugins:[react()],
  publicDir:false,
  build:{
    outDir:'dist-copilot',
    lib:{
      entry:resolve(__dirname,'src/copilot/index.ts'),
      formats:['es'],
      fileName:'index',
      cssFileName:'style',
    },
    rolldownOptions:{external:['react','react/jsx-runtime','js-sha256']},
  },
})
