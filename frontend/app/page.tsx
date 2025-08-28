import Link from 'next/link'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ArrowRight, GitBranch, Zap, Shield, BarChart3 } from 'lucide-react'

export default function HomePage() {
    return (
        <div className="container mx-auto px-4 py-16">
            {/* Hero Section */}
            <div className="text-center mb-16">
                <h1 className="text-4xl font-bold tracking-tight text-gray-900 sm:text-6xl mb-6">
                    AI Code Migration Assistant
                </h1>
                <p className="text-xl text-gray-600 mb-8 max-w-3xl mx-auto">
                    Point at a legacy repo and get a safe, explainable path to modern code—
                    RAG-backed guidance plus automated refactors and typed conversions.
                </p>
                <div className="flex gap-4 justify-center">
                    <Button asChild size="lg">
                        <Link href="/projects">
                            Get Started
                            <ArrowRight className="ml-2 h-4 w-4" />
                        </Link>
                    </Button>
                </div>
            </div>

            {/* Features Grid */}
            <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-6 mb-16">
                <Card>
                    <CardHeader>
                        <GitBranch className="h-8 w-8 text-blue-600 mb-2" />
                        <CardTitle>Repository Analysis</CardTitle>
                        <CardDescription>
                            Connect GitHub/GitLab repos and analyze codebases with AST parsing
                        </CardDescription>
                    </CardHeader>
                </Card>

                <Card>
                    <CardHeader>
                        <Zap className="h-8 w-8 text-yellow-600 mb-2" />
                        <CardTitle>Smart Migration Plans</CardTitle>
                        <CardDescription>
                            AI-generated migration strategies with RAG-backed recommendations
                        </CardDescription>
                    </CardHeader>
                </Card>

                <Card>
                    <CardHeader>
                        <Shield className="h-8 w-8 text-green-600 mb-2" />
                        <CardTitle>Safe Transformations</CardTitle>
                        <CardDescription>
                            Deterministic codemods with type checking and test validation
                        </CardDescription>
                    </CardHeader>
                </Card>

                <Card>
                    <CardHeader>
                        <BarChart3 className="h-8 w-8 text-purple-600 mb-2" />
                        <CardTitle>Progress Tracking</CardTitle>
                        <CardDescription>
                            Real-time dashboards and risk burndown metrics
                        </CardDescription>
                    </CardHeader>
                </Card>
            </div>

            {/* Supported Migrations */}
            <div className="bg-gray-50 rounded-lg p-8">
                <h2 className="text-2xl font-bold text-center mb-8">Supported Migrations</h2>
                <div className="grid md:grid-cols-2 gap-8">
                    <div>
                        <h3 className="text-lg font-semibold mb-4">Python 2 → 3</h3>
                        <ul className="space-y-2 text-gray-600">
                            <li>• Print statement → function conversion</li>
                            <li>• Unicode/bytes handling</li>
                            <li>• urllib2 → requests migration</li>
                            <li>• f-string adoption</li>
                            <li>• pathlib modernization</li>
                        </ul>
                    </div>
                    <div>
                        <h3 className="text-lg font-semibold mb-4">JavaScript → TypeScript</h3>
                        <ul className="space-y-2 text-gray-600">
                            <li>• CommonJS → ESM conversion</li>
                            <li>• JSDoc → TypeScript annotations</li>
                            <li>• Callback → async/await patterns</li>
                            <li>• React class → functional components</li>
                            <li>• Type inference and safety</li>
                        </ul>
                    </div>
                </div>
            </div>
        </div>
    )
}
