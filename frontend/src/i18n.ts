import type { Language } from './apis/types'

const strings = {
  zh: {
    placeholder: '輸入提問',
    send: '送出',
    newConversation: '新對話',
    ttft: (s: number) => `首字 ${s.toFixed(2)} s`,
    reasoning: '思考過程',
    warming: '準備中',
    failed: '暖機失敗',
    contextLength: '對話太長,超過模型上限,請開新對話。',
    laneError: '這一欄發生錯誤:',
    memory: '記憶體',
    cacheSize: '快取大小',
    unreachable: '連線不上',
    notWarmed: '這台還沒暖機完成,稍後再試。',
    monitorOffline: '監控連不上',
  },
  en: {
    placeholder: 'Ask a question',
    send: 'Send',
    newConversation: 'New conversation',
    ttft: (s: number) => `TTFT ${s.toFixed(2)} s`,
    reasoning: 'Reasoning',
    warming: 'Preparing',
    failed: 'Warmup failed',
    contextLength: 'The conversation is too long for the model. Please start a new conversation.',
    laneError: 'This lane hit an error: ',
    memory: 'Memory',
    cacheSize: 'Cache size',
    unreachable: 'Cannot connect',
    notWarmed: 'This machine has not finished warming up. Try again shortly.',
    monitorOffline: 'Monitor unreachable',
  },
}

export function t(language: Language) {
  return strings[language]
}
