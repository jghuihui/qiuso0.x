/**
 * QIU IME 输入法核心引擎
 * 负责：拼音缓冲管理、词库查询、候选词排序、智能学习（用户词频）。
 */
(function (global) {
  'use strict';

  class QIUInputEngine {
    constructor(dict) {
      this.dict = dict || {};
      this.buffer = '';              // 当前拼音缓冲
      this.candidates = [];          // 当前候选词
      this.page = 0;                 // 候选页
      this.pageSize = 9;             // 每页候选数
      this.learning = {};            // 用户词频学习 { word: count }
    }

    /** 输入一个拼音字符 */
    input(ch) {
      if (!/^[a-z]$/i.test(ch)) return false;
      this.buffer += ch.toLowerCase();
      this.page = 0;
      this._refresh();
      return true;
    }

    /** 退格 */
    backspace() {
      if (!this.buffer) return false;
      this.buffer = this.buffer.slice(0, -1);
      this.page = 0;
      this._refresh();
      return true;
    }

    /** 清空缓冲 */
    clear() {
      this.buffer = '';
      this.candidates = [];
      this.page = 0;
    }

    get active() { return this.buffer.length > 0; }

    /** 刷新候选词 */
    _refresh() {
      if (!this.buffer) { this.candidates = []; return; }
      let words = this.dict[this.buffer] ? this.dict[this.buffer].slice() : [];

      // 前缀模糊匹配：当精确匹配不足时，补充相同开头的拼音候选
      if (words.length < this.pageSize) {
        const extra = [];
        for (const key in this.dict) {
          if (key !== this.buffer && key.startsWith(this.buffer)) {
            extra.push(...this.dict[key]);
          }
        }
        // 去重后追加
        for (const w of extra) {
          if (!words.includes(w)) words.push(w);
          if (words.length >= this.pageSize * 3) break;
        }
      }

      // 按用户学习词频排序（稳定的插入排序）
      words.sort((a, b) => (this.learning[b] || 0) - (this.learning[a] || 0));
      this.candidates = words;
    }

    /** 获取当前页候选 */
    currentPage() {
      const start = this.page * this.pageSize;
      return this.candidates.slice(start, start + this.pageSize);
    }

    /** 翻页 */
    nextPage() {
      if ((this.page + 1) * this.pageSize < this.candidates.length) {
        this.page++;
        return true;
      }
      return false;
    }

    prevPage() {
      if (this.page > 0) { this.page--; return true; }
      return false;
    }

    /** 选择候选词，返回该词并清空缓冲（学习词频） */
    select(index) {
      const start = this.page * this.pageSize;
      const word = this.candidates[start + index];
      if (!word) return null;
      this.learning[word] = (this.learning[word] || 0) + 1;
      this.clear();
      return word;
    }

    /** 导出学习数据（供持久化） */
    exportLearning() { return JSON.stringify(this.learning); }

    /** 导入学习数据 */
    importLearning(json) {
      try { this.learning = JSON.parse(json) || {}; } catch (e) { this.learning = {}; }
    }
  }

  global.QIUInputEngine = QIUInputEngine;
})(window);
