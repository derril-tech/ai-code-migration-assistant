'use client'

import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Plus, GitBranch, Clock, AlertCircle } from 'lucide-react'

interface Project {
    id: string
    name: string
    repoUrl: string
    defaultBranch: string
    createdAt: string
    status: 'idle' | 'scanning' | 'migrating' | 'completed'
}

export default function ProjectsPage() {
    const [projects, setProjects] = useState<Project[]>([])
    const [isCreating, setIsCreating] = useState(false)
    const [newProject, setNewProject] = useState({
        name: '',
        repoUrl: '',
        defaultBranch: 'main'
    })

    const handleCreateProject = async () => {
        if (!newProject.name || !newProject.repoUrl) return

        try {
            const response = await fetch('/api/projects', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(newProject)
            })

            if (response.ok) {
                const project = await response.json()
                setProjects([...projects, project])
                setNewProject({ name: '', repoUrl: '', defaultBranch: 'main' })
                setIsCreating(false)
            }
        } catch (error) {
            console.error('Failed to create project:', error)
        }
    }

    const getStatusIcon = (status: Project['status']) => {
        switch (status) {
            case 'scanning':
                return <Clock className="h-4 w-4 text-blue-500" />
            case 'migrating':
                return <GitBranch className="h-4 w-4 text-yellow-500" />
            case 'completed':
                return <AlertCircle className="h-4 w-4 text-green-500" />
            default:
                return <GitBranch className="h-4 w-4 text-gray-400" />
        }
    }

    const getStatusText = (status: Project['status']) => {
        switch (status) {
            case 'scanning':
                return 'Scanning repository...'
            case 'migrating':
                return 'Running migration...'
            case 'completed':
                return 'Migration completed'
            default:
                return 'Ready to migrate'
        }
    }

    return (
        <div className="container mx-auto px-4 py-8">
            <div className="flex justify-between items-center mb-8">
                <div>
                    <h1 className="text-3xl font-bold">Projects</h1>
                    <p className="text-gray-600 mt-2">
                        Manage your code migration projects
                    </p>
                </div>
                <Button onClick={() => setIsCreating(true)}>
                    <Plus className="h-4 w-4 mr-2" />
                    New Project
                </Button>
            </div>

            {/* Create Project Form */}
            {isCreating && (
                <Card className="mb-8">
                    <CardHeader>
                        <CardTitle>Create New Project</CardTitle>
                        <CardDescription>
                            Add a repository to start the migration process
                        </CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-4">
                        <div className="grid grid-cols-2 gap-4">
                            <div>
                                <Label htmlFor="name">Project Name</Label>
                                <Input
                                    id="name"
                                    value={newProject.name}
                                    onChange={(e) => setNewProject({ ...newProject, name: e.target.value })}
                                    placeholder="My Legacy App"
                                />
                            </div>
                            <div>
                                <Label htmlFor="branch">Default Branch</Label>
                                <Input
                                    id="branch"
                                    value={newProject.defaultBranch}
                                    onChange={(e) => setNewProject({ ...newProject, defaultBranch: e.target.value })}
                                    placeholder="main"
                                />
                            </div>
                        </div>
                        <div>
                            <Label htmlFor="repoUrl">Repository URL</Label>
                            <Input
                                id="repoUrl"
                                value={newProject.repoUrl}
                                onChange={(e) => setNewProject({ ...newProject, repoUrl: e.target.value })}
                                placeholder="https://github.com/org/repo"
                            />
                        </div>
                        <div className="flex gap-2">
                            <Button onClick={handleCreateProject}>
                                Create Project
                            </Button>
                            <Button variant="outline" onClick={() => setIsCreating(false)}>
                                Cancel
                            </Button>
                        </div>
                    </CardContent>
                </Card>
            )}

            {/* Projects Grid */}
            <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
                {projects.map((project) => (
                    <Card key={project.id} className="hover:shadow-lg transition-shadow">
                        <CardHeader>
                            <div className="flex items-center justify-between">
                                <CardTitle className="text-lg">{project.name}</CardTitle>
                                {getStatusIcon(project.status)}
                            </div>
                            <CardDescription className="text-sm">
                                {project.repoUrl}
                            </CardDescription>
                        </CardHeader>
                        <CardContent>
                            <div className="space-y-2">
                                <div className="flex items-center text-sm text-gray-600">
                                    <GitBranch className="h-4 w-4 mr-2" />
                                    {project.defaultBranch}
                                </div>
                                <div className="text-sm text-gray-500">
                                    {getStatusText(project.status)}
                                </div>
                                <div className="flex gap-2 mt-4">
                                    <Button size="sm" variant="outline">
                                        View Details
                                    </Button>
                                    <Button size="sm">
                                        Start Migration
                                    </Button>
                                </div>
                            </div>
                        </CardContent>
                    </Card>
                ))}
            </div>

            {projects.length === 0 && !isCreating && (
                <div className="text-center py-12">
                    <GitBranch className="h-12 w-12 text-gray-400 mx-auto mb-4" />
                    <h3 className="text-lg font-medium text-gray-900 mb-2">
                        No projects yet
                    </h3>
                    <p className="text-gray-600 mb-4">
                        Get started by creating your first migration project
                    </p>
                    <Button onClick={() => setIsCreating(true)}>
                        <Plus className="h-4 w-4 mr-2" />
                        Create Project
                    </Button>
                </div>
            )}
        </div>
    )
}
