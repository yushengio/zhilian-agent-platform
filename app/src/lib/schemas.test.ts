import { describe, expect, it } from 'vitest';
import { agentSchema, getFieldValidationMessage } from './schemas';

describe('agent configuration schema', () => {
  it('accepts the persisted task 02 config shape without key conversion', () => {
    const value = {
      name: 'Support Agent',
      type: 'conversational',
      model_id: 1,
      config: {
        system_prompt: 'Answer clearly',
        prompt_id: null,
        temperature: 0.7,
        max_tokens: 4096,
        top_p: 1,
        rag_enabled: true,
        knowledge_base_ids: [3],
        retrieval_strategy: 'hybrid',
        top_k: 5,
        similarity_threshold: 0.5,
        tools_enabled: true,
        tool_ids: [7],
        welcome_message: '',
        suggested_questions: ['What can you do?'],
        max_turns: 20,
        timeout: 60,
      },
    };
    expect(agentSchema.parse(value)).toEqual(value);
  });

  it('maps backend parameter validation to its field name', () => {
    expect(getFieldValidationMessage(new Error('参数错误: max_tokens: 不能超过 32768'))).toEqual({
      field: 'max_tokens',
      message: '不能超过 32768',
    });
  });
});
