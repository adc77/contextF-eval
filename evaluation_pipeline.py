"""
Evaluation pipeline for contextF efficiency testing
Compares contextF selective context vs complete context dump
"""

import os
import json
import asyncio
import time
from typing import Dict, List, Any
from contextF import ContextBuilder
from contextF.utils import TokenCounter
from openai_client import OpenAIClient
from dotenv import load_dotenv

load_dotenv()

class EvaluationPipeline:
    """Pipeline to evaluate contextF efficiency against complete context"""
    
    def __init__(self, papers_dir: str = "papersMDs", queries_file: str = "test_queries.txt"):
        self.papers_dir = papers_dir
        self.queries_file = queries_file
        self.openai_client = OpenAIClient()
        
        # Initialize contextF and token counter
        self.context_builder = ContextBuilder(
            docs_path=papers_dir,
            max_context_tokens=20000,
            context_window_tokens=2000,
            openai_api_key=os.getenv("OPENAI_API_KEY")
        )
        self.token_counter = TokenCounter()
        
        # Load complete context once
        self.complete_context = self._load_complete_context()
        self.complete_context_tokens = self.token_counter.count_tokens_in_text(self.complete_context)
        
        print(f"Initialized evaluation pipeline:")
        print(f"  - Papers directory: {papers_dir}")
        print(f"  - Complete context tokens: {self.complete_context_tokens:,}")
        print(f"  - Files loaded: {len([f for f in os.listdir(papers_dir) if f.endswith('.md')])}")
        
    def _load_complete_context(self) -> str:
        """Load all papers content as complete context"""
        complete_content = []
        
        for filename in os.listdir(self.papers_dir):
            if filename.endswith('.md'):
                filepath = os.path.join(self.papers_dir, filename)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        content = f.read()
                        complete_content.append(f"=== {filename} ===\n{content}\n")
                except Exception as e:
                    print(f"Error reading {filename}: {e}")
        
        return "\n".join(complete_content)
    
    def _load_queries(self) -> List[str]:
        """Load queries from file"""
        queries = []
        
        with open(self.queries_file, 'r', encoding='utf-8') as f:
            content = f.read().strip()
            # Split by empty lines and filter out empty strings
            queries = [q.strip() for q in content.split('\n\n') if q.strip()]
        
        return queries
    
    def _get_accurate_context_tokens(self, context: str) -> int:
        """Get accurate token count for context using TokenCounter"""
        return self.token_counter.count_tokens_in_text(context)
    
    async def _generate_response_with_complete_context(self, query: str) -> Dict[str, Any]:
        """Generate response using complete context"""
        start_time = time.time()
        
        prompt = f"""Based on the following research papers, please answer this question:

Question: {query}

Research Papers:
{self.complete_context}

Please provide a comprehensive answer based on the information in these papers."""
        
        try:
            response = await self.openai_client.chat_completion(
                prompt=prompt,
                model="gpt-4.1-mini",
                temperature=0.3
            )
            
            end_time = time.time()
            
            return {
                "response": response,
                "method": "complete_context",
                "processing_time": end_time - start_time,
                "context_tokens": self.complete_context_tokens,
                "error": None
            }
            
        except Exception as e:
            return {
                "response": "",
                "method": "complete_context", 
                "processing_time": time.time() - start_time,
                "context_tokens": 0,
                "error": str(e)
            }
    
    async def _generate_response_with_contextf(self, query: str) -> Dict[str, Any]:
        """Generate response using contextF selective context"""
        start_time = time.time()
        
        try:
            # Build selective context using contextF
            context_result = self.context_builder.build_context(query=query)
            
            # Get accurate token count for the contextF selected context
            accurate_context_tokens = self._get_accurate_context_tokens(context_result['context'])
            
            prompt = f"""Based on the following research papers, please answer this question:

Question: {query}

Research Papers:
{context_result['context']}

Please provide a comprehensive answer based on the information in these papers."""
            
            response = await self.openai_client.chat_completion(
                prompt=prompt,
                model="gpt-4.1-mini",
                temperature=0.3
            )
            
            end_time = time.time()
            
            return {
                "response": response,
                "method": "contextf",
                "processing_time": end_time - start_time,
                "context_tokens": accurate_context_tokens,
                "contextf_reported_tokens": context_result['context_tokens'],  # Keep original for comparison
                "files_used": len(context_result['files_used']),
                "error": None
            }
            
        except Exception as e:
            return {
                "response": "",
                "method": "contextf",
                "processing_time": time.time() - start_time,
                "context_tokens": 0,
                "files_used": 0,
                "error": str(e)
            }
    
    async def _judge_responses(self, query: str, response1: Dict, response2: Dict) -> Dict[str, Any]:
        """Use LLM judge to evaluate both responses"""
        
        judge_prompt = f"""You are an expert evaluator comparing two AI responses to a research question.

Question: {query}

Response A (Method: {response1['method']}):
{response1['response']}

Response B (Method: {response2['method']}):
{response2['response']}

Please evaluate both responses on the following criteria (rate 1-10):
1. Accuracy: How factually correct is the response?
2. Completeness: How thoroughly does it answer the question?
3. Relevance: How relevant is the information provided?
4. Clarity: How clear and well-structured is the response?

Provide your evaluation in the following JSON format:
{{
    "response_a": {{
        "accuracy": <score>,
        "completeness": <score>,
        "relevance": <score>,
        "clarity": <score>,
        "total": <sum of scores>
    }},
    "response_b": {{
        "accuracy": <score>,
        "completeness": <score>,
        "relevance": <score>,
        "clarity": <score>,
        "total": <sum of scores>
    }},
    "winner": "<response_a or response_b or tie>",
    "reasoning": "<brief explanation of your judgment>"
}}"""
        
        try:
            judgment = await self.openai_client.chat_completion(
                prompt=judge_prompt,
                model="gpt-4.1",
                temperature=0.1
            )
            
            # Parse JSON response
            judgment_data = json.loads(judgment)
            return judgment_data
            
        except Exception as e:
            return {
                "error": f"Judge evaluation failed: {str(e)}",
                "response_a": {"accuracy": 0, "completeness": 0, "relevance": 0, "clarity": 0, "total": 0},
                "response_b": {"accuracy": 0, "completeness": 0, "relevance": 0, "clarity": 0, "total": 0},
                "winner": "error",
                "reasoning": "Evaluation failed"
            }
    
    async def run_evaluation(self) -> Dict[str, Any]:
        """Run complete evaluation pipeline"""
        print("Starting contextF evaluation pipeline...")
        print("=" * 60)
        
        queries = self._load_queries()
        results = []
        
        for i, query in enumerate(queries, 1):
            print(f"\nProcessing Query {i}/{len(queries)}")
            print(f"Query: {query[:100]}...")
            
            # Generate responses with both methods
            print("  - Generating response with complete context...")
            complete_response = await self._generate_response_with_complete_context(query)
            
            print("  - Generating response with contextF...")
            contextf_response = await self._generate_response_with_contextf(query)
            
            # Judge the responses
            print("  - Evaluating responses with LLM judge...")
            judgment = await self._judge_responses(query, complete_response, contextf_response)
            
            # Compile result
            result = {
                "query_id": i,
                "query": query,
                "complete_context_response": complete_response,
                "contextf_response": contextf_response,
                "judgment": judgment,
                "efficiency_metrics": {
                    "contextf_tokens": contextf_response.get('context_tokens', 0),
                    "complete_tokens": complete_response.get('context_tokens', 0),
                    "token_reduction": 1 - (contextf_response.get('context_tokens', 0) / max(complete_response.get('context_tokens', 1), 1)),
                    "contextf_time": contextf_response.get('processing_time', 0),
                    "complete_time": complete_response.get('processing_time', 0)
                }
            }
            
            results.append(result)
            
            # Print quick summary
            winner = judgment.get('winner', 'unknown')
            token_reduction = result['efficiency_metrics']['token_reduction'] * 100
            contextf_tokens = contextf_response.get('context_tokens', 0)
            complete_tokens = complete_response.get('context_tokens', 0)
            print(f"  - Winner: {winner}")
            print(f"  - Token reduction: {token_reduction:.1f}%")
            print(f"  - Tokens: {contextf_tokens:,} vs {complete_tokens:,}")
        
        return {
            "evaluation_summary": self._generate_summary(results),
            "detailed_results": results,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
        }
    
    def _generate_summary(self, results: List[Dict]) -> Dict[str, Any]:
        """Generate evaluation summary statistics"""
        total_queries = len(results)
        
        # Count wins
        contextf_wins = sum(1 for r in results if r['judgment'].get('winner') == 'response_b')
        complete_wins = sum(1 for r in results if r['judgment'].get('winner') == 'response_a')
        ties = sum(1 for r in results if r['judgment'].get('winner') == 'tie')
        errors = sum(1 for r in results if r['judgment'].get('winner') == 'error')
        
        # Calculate average scores
        contextf_scores = []
        complete_scores = []
        
        for result in results:
            judgment = result['judgment']
            if 'response_a' in judgment and 'response_b' in judgment:
                complete_scores.append(judgment['response_a'].get('total', 0))
                contextf_scores.append(judgment['response_b'].get('total', 0))
        
        # Efficiency metrics
        avg_token_reduction = sum(r['efficiency_metrics']['token_reduction'] for r in results) / total_queries
        avg_contextf_tokens = sum(r['efficiency_metrics']['contextf_tokens'] for r in results) / total_queries
        avg_complete_tokens = sum(r['efficiency_metrics']['complete_tokens'] for r in results) / total_queries
        
        return {
            "total_queries": total_queries,
            "wins": {
                "contextf": contextf_wins,
                "complete_context": complete_wins,
                "ties": ties,
                "errors": errors
            },
            "win_rates": {
                "contextf": contextf_wins / total_queries,
                "complete_context": complete_wins / total_queries,
                "tie_rate": ties / total_queries
            },
            "average_scores": {
                "contextf": sum(contextf_scores) / len(contextf_scores) if contextf_scores else 0,
                "complete_context": sum(complete_scores) / len(complete_scores) if complete_scores else 0
            },
            "efficiency": {
                "average_token_reduction": avg_token_reduction,
                "average_contextf_tokens": avg_contextf_tokens,
                "average_complete_tokens": avg_complete_tokens,
                "efficiency_ratio": avg_contextf_tokens / max(avg_complete_tokens, 1)
            }
        }
    
    def save_results(self, results: Dict[str, Any], filename: str = "contextf_evaluation_results.json"):
        """Save evaluation results to file"""
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        print(f"\nResults saved to {filename}")
    
    def _analyze_token_counting_accuracy(self, detailed_results: List[Dict]) -> Dict[str, Any]:
        """Analyze accuracy of token counting between methods"""
        differences = []
        
        for result in detailed_results:
            contextf_response = result.get('contextf_response', {})
            accurate_tokens = contextf_response.get('context_tokens', 0)
            reported_tokens = contextf_response.get('contextf_reported_tokens', 0)
            
            if accurate_tokens > 0 and reported_tokens > 0:
                differences.append(abs(accurate_tokens - reported_tokens))
        
        if not differences:
            return None
        
        return {
            'avg_difference': sum(differences) / len(differences),
            'max_difference': max(differences),
            'min_difference': min(differences),
            'total_comparisons': len(differences)
        }
    
    def print_summary(self, results: Dict[str, Any]):
        """Print evaluation summary"""
        summary = results['evaluation_summary']
        
        print("\n" + "=" * 60)
        print("CONTEXTF EVALUATION SUMMARY")
        print("=" * 60)
        
        print(f"\nTotal Queries Evaluated: {summary['total_queries']}")
        
        print(f"\nWin Distribution:")
        print(f"  ContextF Wins: {summary['wins']['contextf']} ({summary['win_rates']['contextf']:.1%})")
        print(f"  Complete Context Wins: {summary['wins']['complete_context']} ({summary['win_rates']['complete_context']:.1%})")
        print(f"  Ties: {summary['wins']['ties']} ({summary['win_rates']['tie_rate']:.1%})")
        
        print(f"\nAverage Quality Scores (out of 40):")
        print(f"  ContextF: {summary['average_scores']['contextf']:.1f}")
        print(f"  Complete Context: {summary['average_scores']['complete_context']:.1f}")
        
        print(f"\nEfficiency Metrics:")
        print(f"  Average Token Reduction: {summary['efficiency']['average_token_reduction']:.1%}")
        print(f"  ContextF Avg Tokens: {summary['efficiency']['average_contextf_tokens']:,.0f}")
        print(f"  Complete Context Avg Tokens: {summary['efficiency']['average_complete_tokens']:,.0f}")
        print(f"  Efficiency Ratio: {summary['efficiency']['efficiency_ratio']:.3f}")
        
        # Show token counting accuracy comparison
        contextf_vs_reported = self._analyze_token_counting_accuracy(results['detailed_results'])
        if contextf_vs_reported:
            print(f"\nToken Counting Accuracy:")
            print(f"  Avg ContextF Accurate vs Reported: {contextf_vs_reported['avg_difference']:.1f} tokens")
            print(f"  Max difference: {contextf_vs_reported['max_difference']} tokens")
        
        print("\n" + "=" * 60)

async def main():
    """Run the evaluation pipeline"""
    pipeline = EvaluationPipeline()
    
    try:
        results = await pipeline.run_evaluation()
        pipeline.print_summary(results)
        pipeline.save_results(results)
        
    except Exception as e:
        print(f"Evaluation failed: {e}")
        raise

if __name__ == "__main__":
    asyncio.run(main())
