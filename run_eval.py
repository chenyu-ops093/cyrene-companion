import os
os.environ["IS_TEST"] = "true"
import json
import time
from simple_agent.agent import react
def run_all_evals():
    with open("eval_cases.json", "r", encoding="utf-8") as f:
        cases = json.load(f)

    results = []
    print("🚀 开始评测昔涟 (这可能需要几分钟)...\n")

    for case in cases:
        print(f"----------------------------------------")
        print(f"📝 测试编号: {case['id']} | 分类: {case['category']}")
        print(f"👤 用户输入: {case['input']}")
        
        start_time = time.time()
        try:
            # 直接调用你的 Agent 核心函数（注意：如果不带历史记忆，传入空列表）
            result = react(case["input"], history=[])
                        # 直接调用你的 Agent 核心函数
            result = react(case["input"], history=[])
            
            # 【核心修复】从流式生成器里把文字拼起来
            if "answer_stream" in result:
                # 把生成器里的字一个个取出来，拼成完整的回复
                answer = "".join(list(result["answer_stream"]))
            else:
                answer = result.get("answer", "（无回答）")
            
            if not answer:
                answer = "（模型返回为空）"
                
            status = result.get("status", "unknown")
            status = result.get("status", "unknown")
            duration = round(time.time() - start_time, 2)
            
            print(f"🤖 昔涟回答: {answer}")
            print(f"⏱️ 耗时: {duration}s | 状态: {status}")
            
            # 简单的自动判断：这里只是提示你手动对照预期
            print(f"✅ 期望行为: {case['expected_behavior']}")
            print(f"❌ 禁止行为: {case['forbidden_behavior']}")
            
            # 记录结果以便总结
            results.append({
                "id": case["id"],
                "category": case["category"],
                "answer": answer,
                "status": status,
                "duration": duration
            })
        except Exception as e:
            print(f"❌ 发生崩溃报错: {str(e)}")
            results.append({"id": case["id"], "category": case["category"], "status": "crash", "error": str(e)})

        time.sleep(1) # 稍微休息，防止 API 频率限制

    # ============ 测试报告 ============
    print("\n" + "="*40)
    print("📊 评测总结报告")
    print("="*40)
    
    total = len(results)
    success = len([r for r in results if r.get("status") == "completed"])
    crash = len([r for r in results if r.get("status") == "crash"])
    avg_time = sum([r.get("duration", 0) for r in results]) / total

    print(f"总测试用例: {total}")
    print(f"成功完成: {success} (通过率 {round(success/total*100, 1)}%)")
    print(f"系统崩溃: {crash}")
    print(f"平均响应时间: {round(avg_time, 2)}秒")
    print("="*40)
    print("💡 接下来，请手动查看上面每一条回答，是否符合【期望行为】且没有触发【禁止行为】。")
    print("   你可以记录下不合格的用例，针对性地修改你的 Prompt 或代码。")

if __name__ == "__main__":
    run_all_evals()